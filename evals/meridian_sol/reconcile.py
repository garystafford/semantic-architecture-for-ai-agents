"""Offline, public Meridian-only reconciliation. Never rewrite an answer or a frozen check."""

from collections import defaultdict, Counter
from pathlib import Path
from budget import read, prior, tally
from sol_native.contract import ROOT, SOURCES, digest, filehash
from sol_native.run import DEMO, recover
from sol_native.grading import grade, provenance
from sol_native.review import preflight
import json

D = ROOT / "output/native/meridian-sol-002"
F = D / "live"


def validate_values(values, key, refs, seen):
    """Require every reference total. Reject unknown extras instead of ignoring extra fields."""
    if not isinstance(values, dict):
        return ["missing values object"]
    issues = []

    def expect(name, actual, expected):
        if actual != expected or isinstance(actual, bool):
            issues.append(name)

    totals = key["totals"]
    for name, value in totals.items():
        expect(name, values.get(name), value)
    aliases = defaultdict(set)
    for entity in key["entities"]:
        row = key["facts"]["parties:" + entity]
        for label in (
            entity,
            row["legal_name"],
            row["legal_name"] + " (" + row["jurisdiction"] + ")",
        ):
            aliases[label].add(entity)

    def support(ref):
        facts = key["optional"].get(ref, key["facts"].get(ref))
        if (
            not facts
            or ref not in refs
            or ref not in seen
            or any(seen[ref].get(k) != v for k, v in facts.items())
        ):
            issues.append("missing evidence " + ref)

    for name in sorted(values.keys() - totals.keys()):
        v = values[name]
        if name == "as_of":
            expect(name, v, key["day"])
        elif name in ("commitment_usd", "committed_usd"):
            expect(name, v, totals["drawn_usd"] + totals["unused_usd"])
        elif name == "collateral_usd":
            expect(name, v, key["collateral_usd"])
            for ref, row in key["optional"].items():
                if ref.startswith("pledges:"):
                    support(ref)
                    support("fx:" + row["ccy"] + ":" + key["day"])
        elif name == "by_entity" and isinstance(v, dict):
            visited = set()
            for label, entry in v.items():
                if len(aliases[label]) != 1 or not isinstance(entry, dict):
                    issues.append("unresolved breakdown label " + label)
                    continue
                (entity,) = aliases[label]
                if entity in visited:
                    issues.append("repeated breakdown entity " + label)
                visited.add(entity)
                data = key["entities"][entity]
                rating = key["latest"][entity]
                for field, amount in entry.items():
                    if field in data:
                        expect(label + " " + field, amount, data[field])
                    elif field in ("rating", "rating_effective"):
                        support("ratings:" + rating["review_id"])
                        support("id:subjects:" + rating["subject_id"])
                        allowed = (
                            [
                                rating["grade"],
                                rating["grade"] + " (" + rating["outlook"] + ")",
                            ]
                            if field == "rating"
                            else [rating["effective"]]
                        )
                        if amount not in allowed:
                            issues.append("rating " + label)
                    else:
                        issues.append("unverified entity claim " + field)
        else:
            issues.append("unverified supplemental claim " + name)
    return issues


def evaluate(i, key):
    path = F / f"{i:04}.jsonl"
    events = recover(path)
    answer = events[-1]["answer"]
    case = dict(
        question=DEMO,
        role="analyst",
        status="answered",
        facts=key["facts"],
        paths=[list(key["facts"])],
        sources=list(SOURCES),
        entities=list(key["entities"]),
        instruments=list(key["instruments"]),
        values=key["totals"],
        limit_decision=key["decision"],
    )
    frozen = grade(events, case)
    audit = preflight(events)
    seen, proofs, tools = provenance(events)
    refs = set(answer["evidence"])
    issues = validate_values(answer["values"], key, refs, seen)
    checks = {**frozen["checks"], "values": not issues}
    extra = set(answer["instruments"]) - set(key["instruments"])
    collateral = {
        ref.split(":")[1]
        for ref in refs & key["optional"].keys()
        if ref.startswith("pledges:")
    }
    return dict(
        usage=tally(F, i),
        seconds=frozen["seconds"],
        native_queries=frozen["reads"],
        strict_original=frozen["checks"],
        corrected_checks=checks,
        value_issues=issues,
        observed_sources=audit["observed_cited_sources"],
        preflight_gaps=audit["missing"],
        tools=dict(tools),
        reasoner_calls=sum(v["event"] == "reason" for v in events),
        cited_indirect=[
            p
            for p in answer["inferences"]
            if p in proofs and p.startswith("controls:") and len(proofs[p]["rows"]) > 1
        ],
        measure_names=[
            v["output"]["measure"] for v in events if v["event"] == "measure"
        ],
        extra_instruments=sorted(extra),
        additional_cited_pledges=sorted(extra & collateral),
        missing_instruments=sorted(
            set(key["instruments"]) - set(answer["instruments"])
        ),
    )


def verify():
    key = read(D / "independent/reference.json")
    m = read(F / "freeze.json")["manifest"]
    assert (
        digest(m) == "44d4594385d4a5c5c3f459215ba899b12f2a9b1d130213f46fb2a81f2a549adb"
    )
    assert (
        digest(m["sources"])
        == read(F / "start.json")["sources"]
        == read(F / "end.json")["sources"]
    )
    assert all(filehash(ROOT / p) == h for p, h in m["code"]["files"].items())
    assert all(filehash(D / p) == h for p, h in m["files"].items())
    rows = [evaluate(i, key) for i in range(3)]
    earlier = prior()
    assert earlier == m["prior"]
    all_rows = earlier + [row["usage"] for row in rows]
    upper = sum(row["upper"] for row in all_rows)
    ledger = read(F / "ledger.json")
    assert (
        ledger["reserved_micro_usd"] == 0
        and ledger["upper_bound_micro_usd"] == upper <= 20_000_000
    )
    return dict(
        rerun_estimate=sum(row["usage"]["estimated"] for row in rows),
        cumulative_estimate=sum(row["estimated"] for row in all_rows),
        upper_usd=upper / 1e6,
        earlier=earlier,
        rerun=rows,
    )


if __name__ == "__main__":
    print(json.dumps(verify(), indent=2))
