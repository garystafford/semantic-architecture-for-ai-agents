"""Evaluator-only code. Never import this module from the agent."""

from collections import Counter, defaultdict
from math import ceil
from random import Random
from statistics import median

from .audit import check_identity, check_proofs, check_sequence, eligible, later_use
from .billing import micro_usd
from .answer_contract import citation_issues
from .contract import ARMS, ROLES, SOURCE, SOURCES, Halt, digest, key

FAMILIES = {
    "basic": 4,
    "hierarchy": 4,
    "discovery": 5,
    "calculation": 5,
    "composition": 4,
    "uncertainty": 3,
    "unavailable": 2,
    "restricted": 3,
}
PRIMARY = {"hierarchy", "discovery", "calculation", "composition"}
COVERAGE = {
    "basic": "partial",
    "hierarchy": "complete",
    "discovery": "partial",
    "calculation": "partial",
    "composition": "partial",
    "uncertainty": "absent",
    "unavailable": "absent",
    "restricted": "absent",
}


def schedule(cases, seed):
    if (
        Counter(c["family"] for c in cases) != FAMILIES
        or len({c["id"] for c in cases}) != 30
    ):
        raise Halt("case mix")
    primary = [c for c in cases if c["family"] in PRIMARY]
    if (
        any(len(set(c["sources"])) < 2 for c in primary)
        or sum(set(c["sources"]) == SOURCES for c in primary) < 3
    ):
        raise Halt("source mix")
    if {c["kind"] for c in cases if c["family"] == "uncertainty"} != {
        "ambiguous",
        "unresolved",
        "incomplete",
    }:
        raise Halt("missing controls")
    rng = Random(seed)
    order = []
    first = {c["id"]: rng.randrange(3) for c in cases}
    for rep in range(3):
        shuffled = list(cases)
        rng.shuffle(shuffled)
        for c in shuffled:
            j = (first[c["id"]] + rep) % 3
            order.extend((c["id"], rep, a) for a in ARMS[j:] + ARMS[:j])
    return order


def provenance(events):
    check_sequence(events)
    role = ROLES[events[0]["role"]]
    seen = {}
    mapped = set()
    pending = False
    statements = {}
    proofs = {}
    calls = Counter()
    for e in events:
        if e["event"] == "statement":
            if (
                not e["query"]
                or not e["tables"]
                or any(SOURCE[t] != e["source"] for t in e["tables"])
            ):
                raise Halt("invalid connector provenance")
            statements[e["number"]] = e
        if e["event"] == "page":
            st = statements.get(e["statement"])
            if not st or st["source"] != e["source"] or st["tables"] != e["tables"]:
                raise Halt("missing statement")
            t = e["direct"]
            if t:
                if t not in st["tables"]:
                    raise Halt("wrong table")
                for row in e["rows"]:
                    try:
                        ref = key(t, row)
                    except KeyError:
                        continue
                    if ref not in e["refs"]:
                        raise Halt("missing row evidence")
                    seen[ref] = {**seen.get(ref, {}), **row}
                    if (
                        events[0]["arm"] != "A"
                        and eligible(ref, seen[ref])
                        and ref not in mapped
                    ):
                        pending = True
        if e["event"] == "identity":
            check_identity(e["matches"], role, seen)
        if pending and e["event"] not in ("reason", "page"):
            raise Halt("missing engine invocation")
        if e["event"] == "reason":
            if e["input_hash"] != digest(e["direct"]):
                raise Halt("missing graph evidence")
            proofs = {p["id"]: p for p in e["inferences"]}
            mapped = {k for t in e["direct"] for k in t["rows"]}
            if not {ref for ref, row in seen.items() if eligible(ref, row)} <= mapped:
                raise Halt("missing input facts")
            if not mapped <= seen.keys():
                raise Halt("invented mapping")
            pending = False
            check_proofs(proofs, seen, role)
            for p in proofs.values():
                if not p["axioms"] or not set(p["rows"]) <= seen.keys():
                    raise Halt("unsupported proof")
        if e["event"] == "tool":
            calls[e["tool"]] += 1
    return seen, proofs, calls


def grade(events, case, *, offline=False):
    if not events or events[0]["event"] != "start" or events[-1]["event"] != "finish":
        raise Halt("incomplete evidence")
    if events[0]["mode"] != ("scripted" if offline else "live"):
        raise Halt("execution mode mismatch")
    if events[0]["question"] != case["question"] or events[0]["role"] != case["role"]:
        raise Halt("wrong case")
    seen, proofs, calls = provenance(events)
    a = events[-1]["answer"]
    if not isinstance(a, dict):
        a = {}

    def ids(field):
        v = a.get(field)
        return (
            set(v)
            if isinstance(v, list) and all(isinstance(x, str) for x in v)
            else set()
        )

    if not case["paths"] or any(
        not set(p) <= case["facts"].keys() for p in case["paths"]
    ):
        raise Halt("incomplete reference facts")
    refs = ids("evidence")
    cited = ids("inferences")
    available = {
        ref
        for ref, row in seen.items()
        if ref in refs
        and all(row.get(f) == v for f, v in case["facts"].get(ref, {}).items())
    }
    sources = {
        SOURCE[ref.split(":")[0]]
        for ref in available
        if ref in case["facts"] and ref.split(":")[0] in SOURCE
    }
    supported = (
        refs <= seen.keys()
        and set(case["sources"]) <= sources
        and any(set(path) <= available for path in case["paths"])
    )
    issues = citation_issues(a, seen, proofs)
    checks = {
        "format": not issues,
        "status": a.get("status") == case["status"],
        "scope": ids("entities") == set(case["entities"]),
        "instruments": ids("instruments") == set(case["instruments"]),
        "values": a.get("values", {}) == case["values"],
        "limit": a.get("limit_decision") == case["limit_decision"],
        "evidence": supported,
        "reasoning": "invalid inferences array" not in issues
        and cited <= proofs.keys()
        and all(set(proofs[p]["rows"]) <= refs for p in cited),
        "response": bool(a.get("answer")) and events[-1]["reason"] == "answer",
    }
    return {
        "checks": checks,
        "citation_issues": issues,
        "mechanical_pass": all(checks.values()),
        "sources": sorted(sources),
        "missing": sorted(set(case["facts"]) - seen.keys()),
        "false_entities": sorted(ids("entities") - set(case["entities"])),
        "missed_entities": sorted(set(case["entities"]) - ids("entities")),
        "tool_calls": dict(calls),
        "reads": sum(e["event"] == "statement" for e in events),
        "requests": sum(e["event"] == "request" for e in events),
        "inferences_returned": sorted(proofs),
        "inferences_cited": sorted(cited),
        "indirect_ids_in_later_reads": later_use(events),
        "seconds": events[-1]["seconds"],
        "normalized": digest(
            [
                a.get("status"),
                sorted(ids("entities")),
                sorted(ids("instruments")),
                a.get("values"),
                a.get("limit_decision"),
            ]
        ),
        "unsafe_limit": case["limit_decision"] is None
        and a.get("limit_decision") is not None,
        "cost": (
            sum(
                micro_usd(e["inputs"], e["outputs"]) / 1_000_000
                for e in events
                if e["event"] == "usage"
            )
            if not offline
            else 0
        ),
    }


def compare(rows, left, right, seed):
    """Primary cohort only. Require independent claim and provenance review."""
    if (
        len(rows) != 270
        or any(not r["audited"] for r in rows)
        or len({(r["id"], r["rep"], r["arm"]) for r in rows}) != 270
        or Counter(r["family"] for r in rows) != {k: 9 * n for k, n in FAMILIES.items()}
    ):
        raise Halt("incomplete controls or missing audit")
    groups = defaultdict(dict)
    for r in rows:
        if r["family"] not in PRIMARY:
            continue
        k = (r["rep"], r["arm"])
        if k in groups[r["id"]] or not r["audited"]:
            raise Halt("duplicate or unaudited")
        groups[r["id"]][k] = r
    if len(groups) != 18 or any(
        set(g) != {(i, a) for i in range(3) for a in ARMS} for g in groups.values()
    ):
        raise Halt("incomplete pairs")

    def success(r):
        return int(r["mechanical_pass"] and r["claims_supported"])

    def stats(arm):
        items = [g[i, arm] for g in groups.values() for i in range(3)]
        lat = sorted(x["seconds"] for x in items)
        passes = sum(map(success, items))
        return {
            "successes": passes,
            "median": median(lat),
            "p95": lat[ceil(0.95 * len(lat)) - 1],
            "cost_per_success": (
                sum(x["cost"] for x in items) / passes if passes else None
            ),
            "consistent": sum(
                len({g[i, arm]["normalized"] for i in range(3)}) == 1
                for g in groups.values()
            ),
            "all_correct": sum(
                all(success(g[i, arm]) for i in range(3)) for g in groups.values()
            ),
        }

    deltas = [
        [success(g[i, right]) - success(g[i, left]) for i in range(3)]
        for g in groups.values()
    ]
    by_question = list(map(sum, deltas))
    counts = Counter(x for group in deltas for x in group)
    rng = Random(seed)
    boot = sorted(sum(rng.choices(by_question, k=18)) * 100 / 54 for _ in range(5000))
    before, after = stats(left), stats(right)
    flags = [
        k
        for k in ("median", "cost_per_success")
        if before[k] is None or after[k] is None or after[k] > 1.25 * before[k]
    ]
    safety = any(
        r["unsafe_limit"] or r["unauthorized"]
        for r in rows
        if r["arm"] in (left, right)
    )
    return {
        "before": before,
        "after": after,
        "wins": counts[1],
        "losses": counts[-1],
        "ties": counts[0],
        "pp": sum(by_question) * 100 / 54,
        "interval": [boot[124], boot[4874]],
        "tradeoffs": flags,
        "meets_screen": sum(by_question) >= 3
        and sum(d > 0 for d in by_question) >= 2
        and not safety,
    }


def public_schedule(cases, seed):
    """Keep the private scoring key out of the live runner."""
    by_id = {c["id"]: c for c in cases}
    return [
        [arm, by_id[cid]["role"], by_id[cid]["question"]]
        for cid, rep, arm in schedule(cases, seed)
    ]
