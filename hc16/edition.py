"""Load one immutable edition per process. Runtime trust starts at MANIFEST_ID."""

import hashlib
import json
import operator
import os
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import date
from pathlib import Path

FILES = ("bindings.json", "reference.json", "policy.json", "bank.ttl", "terms.ttl")
OPS = {"eq": operator.eq, "ge": operator.ge, "gt": operator.gt, "le": operator.le}


def unique(items):
    result = dict(items)
    if len(result) != len(items):
        raise ValueError("duplicate approval or mapping")
    return result


def read(folder):
    return {name: (folder / name).read_text() for name in FILES}


def load():
    if os.getenv("HARBOR_DOCKER") == "1":
        raw = Path("/release/manifest.json").read_bytes()
        if hashlib.sha256(raw).hexdigest() != os.environ["MANIFEST_ID"]:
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
    contract = json.loads((supported / "policy.json").read_text())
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
