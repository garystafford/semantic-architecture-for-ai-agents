"""Evaluate the frozen match index against labels withheld from resolution."""

import json
from collections import Counter, defaultdict
from contextlib import closing

from .report import report
from .resolve import open_index
from .schema import PARTIES


def verify(db):
    manifest = json.loads((db.folder / "manifest.json").read_text())
    if db.counts() != manifest["counts"]:
        raise ValueError("Source counts changed")
    db.reconcile_accounts()
    with closing(open_index(db)) as idx:
        results = {
            (t, i): (status, k, reason)
            for t, i, status, k, reason in idx.execute(
                "SELECT directory,local_id,status,kyc,reason FROM decisions"
            )
        }
        review = {
            (t, i, k)
            for t, i, k in idx.execute("SELECT directory,local_id,kyc FROM concerns")
        }
        reasons = dict(
            idx.execute("SELECT reason,count(*) FROM decisions GROUP BY reason")
        )
    for t, fields in PARTIES.items():
        source_ids = {r[fields[0]] for r in db.read(t)}
        if source_ids != {i for directory, i in results if t == directory}:
            raise ValueError(f"Index mismatch {t}")
    # Measure how often one uncertain source record affects an entire group.
    impacted = {k for _, _, k in review}
    group_reviews = 0
    total = Counter()
    systems = defaultdict(Counter)
    scenarios = defaultdict(Counter)
    sample = []
    n = manifest["groups"]
    targets = {0, 1, n - 1, *[i * n // 16 for i in range(1, 16)]}
    folds = Counter()
    with (db.folder / "evaluation.jsonl").open() as labels:
        for number, line in enumerate(labels):
            truth = json.loads(line)
            if impacted.intersection(truth["group"]["members"]):
                group_reviews += 1
            if number in targets:
                sample.append(truth["group"])
            seen = set()
            for t, i, correct, case in truth["links"]:
                status, k, _reason = results.pop((t, i))
                for metric in [systems[t], scenarios[case], total]:
                    metric["rows"] += 1
                    metric[status] += 1
                    if correct:
                        metric["linkable"] += 1
                    if status == "matched":
                        metric["correct" if k == correct else "false_links"] += 1
                    if (
                        correct
                        and status != "matched"
                        and (t, i, correct) not in review
                    ):
                        metric["missed_candidates"] += 1
                if correct and (t, correct) in seen:
                    folds[t] += 1
                seen.add((t, correct))
    if results or number + 1 != n:
        raise ValueError("Missing evaluation labels")
    checked = []
    for gold in sample:
        r = report(db, gold["root"], 30)
        if r["member_ids"] != gold["members"]:
            raise ValueError("Control perimeter mismatch")
        if r["status"] == "resolved_scope":
            amounts = r["exposure_usd"]
            if (
                [amounts[k] for k in ("drawn", "undrawn", "derivatives", "guarantees")]
                != gold["totals"]
                or r["risk_limit_usd"] != gold["limit"]
                or r["unique_collateral_usd"] != gold["assets"]
                or r["limit_breach_usd"] != max(0, sum(gold["totals"]) - gold["limit"])
            ):
                raise ValueError(f"Financial mismatch: {gold['root']}")
        elif r["limit_breach_usd"] is not None or "exposure_usd" in r:
            raise ValueError("Incomplete report emitted a definitive total")
        checked.append(
            {"root": gold["root"], "name": r["group"], "status": r["status"]}
        )
    total["false_links"] += 0
    total["missed_candidates"] += 0
    summary = dict(
        **manifest,
        identity=total,
        groups_with_review_candidates=group_reviews,
        groups_without_review_candidates=n - group_reviews,
        precision=total["correct"] / total["matched"] if total["matched"] else None,
        recall=total["correct"] / total["linkable"],
        coverage=total["matched"] / total["rows"],
        duplicate_source_profiles=folds,
        by_directory=systems,
        by_scenario=scenarios,
        reasons=reasons,
        checks=checked,
    )
    (db.folder / "verification.json").write_text(json.dumps(summary, indent=2) + "\n")
    return summary
