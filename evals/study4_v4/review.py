"""Private preflight review. Export selected synthetic evidence only after human inspection."""

import re

from .audit import later_use
from .contract import SOURCE, SOURCES, Halt, digest
from .grading import provenance
from .answer_contract import citation_issues

PRIVATE = {
    "tax_no",
    "tax_id",
    "fiscal_code",
    "tax_ref",
    "address",
    "postal_code",
    "postcode",
    "zip_code",
    "post_code",
    "registration",
    "registration_country",
    "registry_no",
    "incorp_ref",
    "company_no",
    "aliases",
}


def sanitize(values):
    if isinstance(values, list):
        return [sanitize(v) for v in values]
    if isinstance(values, dict):
        return {k: sanitize(v) for k, v in values.items() if k not in PRIVATE}
    return values


def preflight(events):
    seen, proofs, calls = provenance(events)
    arm = events[0]["arm"]
    answer = events[-1]["answer"]
    refs = answer.get("evidence", []) if isinstance(answer, dict) else []
    if not isinstance(refs, list) or not all(isinstance(k, str) for k in refs):
        refs = []
    known = set(refs) & seen.keys()
    observed = {SOURCE[k.split(":")[0]] for k in known if k.split(":")[0] in SOURCE}
    missing = set(SOURCES) - observed
    issues = citation_issues(answer, seen, proofs)
    missing.update(issues)
    if arm != "A":
        if not calls["ontology"]:
            missing.add("ontology inspection")
        if not any(
            k.startswith("controls:") and len(p["rows"]) > 1 and set(p["rows"]) <= known
            for k, p in proofs.items()
        ):
            missing.add("supported indirect subsidiary")
    measures = [e for e in events if e["event"] == "measure"]
    if arm == "E" and not measures:
        missing.add("measure")
    statements = []
    for e in events:
        if e["event"] != "statement":
            continue
        q = e["query"]
        if isinstance(q, str):
            # SQL literals may contain unrestricted text. The private journal retains original queries.
            q = re.sub(r"'(?:''|[^'])*'", "'<literal>'", q)
        else:
            q = sanitize(q)
        statements.append({"number": e["number"], "source": e["source"], "query": q})
    return {
        "mode": events[0]["mode"],
        "arm": arm,
        "queries": statements,
        "observed_cited_sources": sorted(observed),
        "expected_sources": sorted(SOURCES),
        "missing": sorted(missing),
        "citation_issues": issues,
        "contributing_candidates": {k: sanitize(seen[k]) for k in sorted(known)},
        "proofs": proofs,
        "id_reappearance": later_use(events),
        "measures": measures,
        "review_required": True,
        "trace_digest": digest(events),
    }


def validate_change_plan(changes, case_ids):
    from collections import Counter

    if (
        len(changes) != 6
        or len({c["id"] for c in changes}) != 6
        or not {c["id"] for c in changes} <= set(case_ids)
        or Counter(c["kind"] for c in changes)
        != {"ownership": 2, "amount": 2, "date_or_eligibility": 2}
    ):
        raise Halt("invalid changed-data plan")
    for c in changes:
        if (
            not c["row_id"]
            or not c["field"]
            or c["before"] == c["after"]
            or c["original_hash"] == c["copy_hash"]
            or not c["integrity_checked"]
            or not c["expected_answer_hash"]
        ):
            raise Halt("unverified changed-data case")
    return [
        (c["id"], r, arm)
        for c in changes
        for r in range(3)
        for arm in ("ABE"[r:] + "ABE"[:r])
    ]


def transitions(plan, original, changed):
    if len(plan) != 54 or set(changed) != set(plan) or not set(plan) <= original.keys():
        raise Halt("incomplete changed-data pairs")
    return {
        arm: {
            label: sum((original[k], changed[k]) == pair for k in plan if k[2] == arm)
            for label, pair in {
                "retained": (True, True),
                "lost": (True, False),
                "gained": (False, True),
                "missed": (False, False),
            }.items()
        }
        for arm in "ABE"
    }
