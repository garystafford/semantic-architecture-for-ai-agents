"""Load one immutable edition per process. Runtime trust starts at MANIFEST_ID."""

import hashlib
import json
import operator
import os
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import date
from pathlib import Path

FILES = (
    "bindings.json",
    "reference.json",
    "policy.json",
    "bank.ttl",
    "terms.ttl",
    "restricted.json",
)
OPS = {"eq": operator.eq, "ge": operator.ge, "gt": operator.gt, "le": operator.le}


def unique(items):
    result = dict(items)
    if len(result) != len(items):
        raise ValueError("duplicate approval or mapping")
    return result


def operational_snapshot(contract):
    if os.getenv("HARBOR_OPERATIONAL") == "1":
        contract["rules"]["snapshot"].update(
            version=2,
            encoding="Ordered source event IDs and recording instants for trade terms, margin and valuations. Order trade rows by trade.",
        )
    return contract


def read(folder):
    contents = {name: (folder / name).read_text() for name in FILES}
    if os.getenv("HARBOR_OPERATIONAL") == "1":
        policy = operational_snapshot(
            json.loads(contents["policy.json"], object_pairs_hook=unique)
        )
        contents["policy.json"] = json.dumps(policy, indent=2)
    return contents


def load():
    if os.getenv("HARBOR_DOCKER") == "1":
        raw = Path("/release/manifest.json").read_bytes()
        if (
            os.getenv("HARBOR_OPERATIONAL") != "1"
            and hashlib.sha256(raw).hexdigest() != os.environ["MANIFEST_ID"]
        ):
            raise ValueError("stale manifest")
        release = json.loads(raw, object_pairs_hook=unique)
        if release.get("credit_releases") or "credit_catalog" in release:
            return release["knowledge"]
    return read(
        Path(
            os.environ.get("HARBOR_PUBLICATION", Path(__file__).with_name("knowledge"))
        )
    )


KNOWLEDGE = load()
BINDINGS, REFERENCE, POLICY = (
    json.loads(KNOWLEDGE[name], object_pairs_hook=unique) for name in FILES[:3]
)


RESTRICTED = json.loads(KNOWLEDGE["restricted.json"], object_pairs_hook=unique)


def validate_private(config):
    trusted = json.loads(
        (Path(__file__).with_name("knowledge") / "restricted.json").read_text()
    )
    minimum = config["disclosure"]["minimum"]
    if type(minimum) is not int or minimum < 5:
        raise ValueError("unsafe disclosure")
    trusted["disclosure"]["minimum"] = minimum
    for key in ("margin", "identifier", "name", "maxAge"):
        x = config["resolution"][key]
        if (
            type(x) is not int
            or x < 0
            or (
                x > trusted["resolution"][key]
                if key == "maxAge"
                else x < trusted["resolution"][key]
            )
        ):
            raise ValueError("unsafe identity rule")
        trusted["resolution"][key] = x
    for key in (
        "relationshipFields",
        "creditRoles",
        "scenarioSources",
        "dimensions",
        "memberSources",
    ):
        values = config["disclosure"][key]
        if not values or not set(values) <= set(trusted["disclosure"][key]):
            raise ValueError("unsafe role expansion")
        trusted["disclosure"][key] = values
    if trusted != config:
        raise ValueError("unrecognized restricted controls")


validate_private(RESTRICTED)

# Each worker selects the legacy rules only for legacy populations.
# This context never supplies a fallback for a missing credit edition.
_legacy = json.loads(Path(__file__).with_name("legacy.json").read_text())
_selected = ContextVar("reporting_policy", default=POLICY)


@contextmanager
def reporting_policy(credit):
    token = _selected.set(POLICY if credit else _legacy)
    try:
        yield
    finally:
        _selected.reset(token)


class CurrentPolicy:
    def __getitem__(self, key):
        return _selected.get()[key]


current = CurrentPolicy()


def dated(day, cut):
    if not (
        POLICY["approval"] == "approved"
        and POLICY["effective"] <= day <= POLICY["until"]
        and POLICY["recorded"] <= cut
    ):
        raise ValueError("no applicable approved edition")
    return POLICY["id"]


def qualifies(rule, record, **context):
    for field, op, target in POLICY["conditions"][rule]:
        value = record.get(field)
        expected = (
            context[target[1:]]
            if isinstance(target, str) and target.startswith("$")
            else target
        )
        if value is None or expected is None or not OPS[op](value, expected):
            return False
    return True


def outcome(**facts):
    for key, expected, label in POLICY["derivatives"]["exceptions"]:
        if facts[key] == expected:
            return label
    raise ValueError("incomplete decision table")


def rounded(n, denominator):
    sign = 1 if n >= 0 else -1
    whole, tail = divmod(abs(n), denominator)
    return sign * (
        whole
        + int(
            2 * tail > denominator
            or (
                2 * tail == denominator
                and (current["currency"]["rounding"] == "half-up" or whole % 2)
            )
        )
    )


def percent(n, d):
    if n is None or not d:
        return None
    scale = 10 ** current["currency"]["decimals"]
    return rounded(n * 100 * scale, d) / scale


def explanation(name, day, cut):
    from .contract import digest

    key = name
    if key not in POLICY["measures"]:
        return {
            "edition": dated(day, cut) + "@" + digest(KNOWLEDGE)[:12],
            "measure": key,
            "rules": {key: POLICY["rules"][key]},
            "as_of": day,
            "known_by": cut,
            "basis": key,
        }
    basis = {
        "balances": POLICY["attribution"],
        "membership": POLICY["attribution"],
        "ratings": POLICY["rating"],
        "scenario": POLICY["scenario"]["base"],
        "gross": POLICY["gross"],
        "group_decisions": POLICY["limit"]["basis"],
        "counterparty_risk": POLICY["derivatives"]["scenario"],
    }.get(key, POLICY["measures"][key]["scope"])
    return dict(
        edition=dated(day, cut) + "@" + digest(KNOWLEDGE)[:12],
        effective=POLICY["effective"],
        recorded=POLICY["recorded"],
        owner=POLICY["owner"],
        basis=basis,
        measure=key,
        rules={
            section: POLICY["rules"][section]
            for section in POLICY["measures"][key]["applies"].split()
        },
        as_of=day,
        known_by=cut,
        **POLICY["measures"][key],
    )


def validate_policy(policy, bindings, reference):
    """Reject unsupported semantics before issuing a bundle. No executable expressions."""

    def check(x, msg):
        if not x:
            raise ValueError("invalid publication: " + msg)

    p = policy
    check(
        p["approval"] == "approved"
        and p["id"]
        and p["owner"]
        and p["id"] != p["supersedes"],
        "approval",
    )
    check(
        date.fromisoformat(p["recorded"])
        <= date.fromisoformat(p["effective"])
        <= date.fromisoformat(p["until"]),
        "effectivity",
    )
    check(
        set(bindings["roles"]) == {"primary", "joint"}
        and len(set(bindings["roles"].values())) == 2
        and all(
            bindings["relations"]["parties"].get(r) == "lines"
            for r in bindings["roles"].values()
        ),
        "borrower role",
    )
    check(
        p["populations"] == {"primary": ["primary"], "liable": ["primary", "joint"]}
        and p["attribution"] in p["populations"],
        "attribution",
    )
    check(
        set(bindings["inputs"]) == set(bindings["views"])
        and set(p["measures"])
        == set(bindings["views"])
        | {"balances", "membership", "gross", "ratings", "scenario"},
        "measure coverage",
    )
    check(
        all(
            all(
                m.get(k)
                for k in ("term", "scope", "unit", "formula", "example", "exclude")
            )
            for m in p["measures"].values()
        ),
        "measure definition",
    )
    check(
        type(p["rating"]["days"]) is int and 0 <= p["rating"]["days"] <= 3650,
        "rating freshness",
    )
    check(
        p["currency"]["scale"] == 1000000
        and p["currency"]["quote"] == "USD"
        and p["currency"]["rounding"] in ("half-up", "half-even")
        and p["currency"]["decimals"] == 2,
        "currency units",
    )
    check(
        p["allocation"] == "largest-remainder-by-obligation"
        and p["scenario"]["base"] in ("primary_undrawn_usd", "undrawn_usd"),
        "allocation or scenario",
    )
    check(
        set(p["limit"]["basis"].values()) <= {"bank_share_minor", "retained_minor"}
        and p["limit"]["basis"]
        and set(p["limit"]["membership"].values()) <= {"descendants", "signed"},
        "limit binding",
    )
    check(
        p["gross"]
        and len(set(p["gross"])) == len(p["gross"])
        and set(p["gross"]) <= {"commitment", "guaranteeFace", "closingMark"},
        "gross components",
    )
    check(set(p["capEvents"].values()) <= {-1, 0, 1}, "cap movements")
    check(
        [r[:2] for r in p["derivatives"]["exceptions"]]
        == [["offset", False], ["run", False], ["run", True]],
        "exception precedence",
    )
    for close in reference["months"]:
        check(
            sum(
                1
                for e in reference["editions"]
                if e["approved"]
                and e["recorded"] <= close
                and e["valid_from"] <= close <= e["valid_until"]
            )
            == 1,
            "reference precedence",
        )
    for name, rows in p["conditions"].items():
        check(
            rows and all(op in OPS and field for field, op, _ in rows),
            "unsupported condition " + name,
        )
    # Database and planner adapters must not acquire new read privileges from policy.
    supported = Path(__file__).with_name("knowledge")
    native = json.loads((supported / "bindings.json").read_text())
    check(bindings == native, "incompatible reader bindings")
    # These are the typed operator signatures accepted by this engine.
    # A publication may adjust thresholds, never weaken identity or legal checks.
    check(
        p["protection"]
        == {
            "priority": "ascending",
            "order": ["security", "guarantee"],
            "haircut": "floor",
            "allowedCrossCurrency": False,
        }
        and p["liability"]
        == {"proportional": "proportional", "missingShare": "withhold"},
        "unsupported recognition rule",
    )
    check(
        p["control"] == {"right": "control", "disputed": False}
        and p["declarations"] == ["complete", "none"],
        "control evidence",
    )
    check(
        p["limit"]["states"]
        == {"exceeded": "breach", "within": "within limit", "uncertain": "review"}
        and p["limit"]["decision"] == "approved"
        and p["derivatives"]["decision"] == "approved",
        "approval states",
    )
    check(
        p["derivatives"]["attributes"]
        == ["master", "netting", "margin", "bank", "jurisdiction", "currency"]
        and type(p["derivatives"]["threshold"]) is int
        and p["derivatives"]["threshold"] >= 0,
        "model inputs",
    )
    check(
        p["rating"]["state"] == "active"
        and set(p["location"].values())
        == {"country", "headquarters", "activity", "risk_country"}
        and len(p["location"]) == 4,
        "reference fields",
    )
    contract = operational_snapshot(json.loads((supported / "policy.json").read_text()))
    check(
        set(p) == set(contract)
        and all(
            set(p[k]) == set(v)
            for k, v in contract.items()
            if isinstance(v, dict) and k != "conditions"
        ),
        "unknown or missing policy keys",
    )
    check(
        p["effective"] <= min(reference["months"])
        and p["until"] >= max(reference["months"]),
        "incomplete closing calendar",
    )
    check(
        all(
            m["unit"] == contract["measures"][k]["unit"]
            and m["term"] == contract["measures"][k]["term"]
            for k, m in p["measures"].items()
        ),
        "incompatible unit or term",
    )

    validate_rules(p, contract)

    # Require evidence for each gate. Permit tightening a boundary (inclusive
    # to exclusive). Identity and version comparisons always require equality.
    def supported_table(key, rows):
        required = contract["conditions"][key]
        if len({json.dumps(row) for row in rows}) != len(rows):
            return False

        def supports(spec, row):
            field, op, value = spec
            candidate, operator, target = row
            return (
                field == candidate
                and type(value) is type(target)
                and value == target
                and (op == operator or (op == "ge" and operator == "gt"))
            )

        return all(
            any(supports(spec, row) for row in rows) for spec in required
        ) and all(any(supports(spec, row) for spec in required) for row in rows)

    check(
        p["conditions"].keys() == contract["conditions"].keys()
        and all(supported_table(key, rows) for key, rows in p["conditions"].items()),
        "unsupported rule operands",
    )


def within(value, end, boundary):
    return value <= end if boundary == "inclusive" else value < end


def compute(section, metric, **inputs):
    """Evaluate only typed arithmetic on named inputs. No language or database access."""

    def visit(node):
        if isinstance(node, str):
            return inputs[node]
        if type(node) is int:
            return node
        op, *arguments = node
        values = [visit(x) for x in arguments]
        if None in values:
            return None
        return {
            "ratio": lambda n, d: 100 * n / d,
            "min": min,
            "add": operator.add,
            "sub": operator.sub,
            "positive": lambda x: max(0, x),
            "percent": percent,
            "share": lambda n, w: rounded(
                n * w, current["rules"]["participation"]["shareUnit"]
            ),
            "sharePercent": lambda n, w: rounded(n * w, 100),
            "floorPercent": lambda n, w: n * w // 100,
            "floorShare": lambda n, w: n * w // current["rules"]["allocation"]["unit"],
        }[op](*values)

    return visit(current["rules"][section][metric])


def validate_rules(p, contract):
    # A different calculation type needs a reviewed operator. Parameter edits
    # must never grant a new data source or remove a required evidence gate.
    reference = contract["rules"]
    actual = p["rules"]
    allowed = {
        ("calendar", "scheduledEnd"): ("inclusive", "exclusive"),
        ("calendar", "earlyEnd"): ("inclusive", "exclusive"),
        ("review", "maxAgeEnd"): ("inclusive", "exclusive"),
        ("ledger", "reconstruction"): (True, False),
        ("allocation", "obligationTie"): ("ascending", "descending"),
        ("allocation", "branchTie"): ("ascending", "descending"),
        ("balances", "busiestTie"): ("ascending", "descending"),
        ("limits", "waiverEnd"): ("inclusive", "exclusive"),
        ("limits", "groupMinimum"): (0, 1),
        ("limits", "missingBorrower"): ("possible", "all"),
        ("scenario", "maximum"): range(1, 101),
        ("dependency", "minDenominator"): range(1, 1000001),
        ("aggregate", "precision"): range(10),
    }
    allowed.update(
        {
            ("control", "priorCloses"): range(1, 13),
            ("allocation", "accountOrder"): ("ascending", "descending"),
            ("collateral", "maxHaircutBP"): range(10001),
            ("dependency", "connection"): ("both", "exact pair"),
            ("aggregate", "percentile"): ("linear", "lower"),
            ("capacity", "extraReservedUses"): ([], ["converted"]),
            ("exposure", "requireAssignedBook"): (True, False),
            ("exposure", "showKnownWhenIncomplete"): (True, False),
            ("ledger", "requireReconciliation"): (True, False),
            ("limits", "generalMinimum"): range(1, 1000001),
            ("control", "propagate"): ("ancestors", "entire group"),
            ("allocation", "bridgeMode"): ("cumulative", "reconciled individual"),
            ("collateral", "priorityTie"): ("withhold", "reject"),
            ("protection", "movementOrder"): (
                ["valid_from", "recorded", "event"],
                ["recorded", "valid_from", "event"],
            ),
            ("review", "priority"): (["effective"], ["effective", "recorded"]),
            ("review", "ties"): ("withhold", "reject"),
            ("participation", "gross"): (
                ["share", "amount", "share_bp"],
                ["floorShare", "amount", "share_bp"],
            ),
            ("participation", "retained"): (
                ["share", "amount", "retained_bp"],
                ["floorShare", "amount", "retained_bp"],
            ),
            ("scenario", "reduction"): (
                ["sharePercent", "base", "percent"],
                ["floorPercent", "base", "percent"],
            ),
        }
    )
    if (
        any(
            k not in contract["reports"]
            or (k != "standard" and v != contract["reports"][k])
            for k, v in p["reports"].items()
        )
        or p["reports"].keys() != contract["reports"].keys()
    ):
        raise ValueError("incompatible report menu")
    if not p["reports"]["standard"] or any(
        contract["reports"]["standard"].get(k) != v
        for k, v in p["reports"]["standard"].items()
    ):
        raise ValueError("unsupported report projection")
    if p["scenario"]["rounding"] != contract["scenario"]["rounding"]:
        raise ValueError("unsupported rounding statement")
    if actual.keys() != reference.keys():
        raise ValueError("incomplete rule set")
    for section, rules in reference.items():
        if actual[section].keys() != rules.keys():
            raise ValueError("missing rule operand")
        for k, default in rules.items():
            value = actual[section][k]
            if type(value) is not type(default) or value not in allowed.get(
                (section, k), (default,)
            ):
                raise ValueError(f"unsupported {section}.{k}")
    for name, measure in p["measures"].items():
        if (
            measure["applies"] != contract["measures"][name]["applies"]
            or not set(measure["applies"].split()) <= actual.keys()
        ):
            raise ValueError("missing measure rule")
        if any(
            measure[k] != contract["measures"][name][k]
            for k in ("formula", "exclude", "scope")
        ):
            raise ValueError("incompatible measure narrative")
    if actual["participation"]["gross"][0] != actual["participation"]["retained"][0]:
        raise ValueError("inconsistent share rounding")
    fx = actual["fx"]
    if fx["quotePerUnit"] * fx["minorPerMajor"] != p["currency"]["scale"]:
        raise ValueError("FX units disagree")


def prior_close(day, months):
    offset = current["rules"]["control"]["priorCloses"]
    return months[months.index(day) - offset] if day in months[offset:] else None


def required(section, **evidence):
    return all(evidence[field] for field in current["rules"][section]["required"])


def identity_at(versions, day, cut):
    eligible = [
        r
        for r in versions
        if r[0] <= day
        and within(day, r[1], current["rules"]["calendar"]["recordEnd"])
        and r[2][:10] <= cut
    ]
    if not eligible:
        return None
    top = max(r[2] for r in eligible)
    latest = [r for r in eligible if r[2] == top]
    if len(latest) != 1:
        raise ValueError("conflicting historical evidence")
    return latest[0]


def measure_names(fields, scenario=False):
    from fnmatch import fnmatchcase

    result = ["scenario"] if scenario else []
    for name, patterns in current["rules"]["report"].items():
        if any(fnmatchcase(field, pattern) for field in fields for pattern in patterns):
            result.append(name)
    return result


def filing_at(rows, role):
    replaced = {
        r.get("replaces")
        for r in rows
        if r["approved"] or not current["rules"]["review"]["requireApprovedReplacement"]
    }
    candidates = [
        r
        for r in rows
        if r.get("event", "") not in replaced
        and r["role"] == role
        and r["designation"] == current["rules"]["review"]["designation"]
    ]
    return candidates[0] if len(candidates) == 1 and candidates[0]["approved"] else None
