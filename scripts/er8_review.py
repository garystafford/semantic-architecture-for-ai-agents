"""Post-scoring diagnostics only. Use control membership to explain remaining ER8 reviews."""

import argparse
import csv
import hashlib
import json
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from pathlib import Path


def verify(path, expected):
    with path.open("rb") as f:
        h = hashlib.sha256()
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    if h.hexdigest() != expected:
        raise ValueError(f"Incorrect artifact for {path}")


def pending(path):
    if path.suffix == ".jsonl":
        with path.open() as file:
            return {
                (t, i): (r, cs)
                for t, i, status, _, r, cs in map(json.loads, file)
                if status == "review"
            }
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        return {
            (t, i): (r, json.loads(c))
            for t, i, r, c in db.execute(
                "select directory,local_id,reason,candidates from decisions where status='review'"
            )
        }


def audit(folder, arm, export=None):
    meta = json.loads((folder / "summary.json").read_text())
    source = (
        folder
        if (folder / "er0.jsonl").exists()
        else Path("output/enterprise") / meta["snapshot"]
    )
    index = source / ("er0.jsonl" if source == folder else "resolution.sqlite")
    labels = source / "evaluation.jsonl"
    verify(index, meta["ER0_sha256"])
    verify(labels, meta["labels_sha256"])
    reviews = pending(index)
    name = "supplemented" if arm == "expanded" else arm
    for directory in [folder / "replay" / name, folder / arm]:
        with (directory / "changes.jsonl").open() as f:
            for _, t, i, _, _ in map(json.loads, f):
                del reviews[t, i]
    scope = {}
    with labels.open() as f:
        for row in map(json.loads, f):
            g = row["group"]
            scope.update((k, g["root"]) for k in g["members"])
    cases = defaultdict(list)
    for (t, i), (reason, candidates) in reviews.items():
        for root in {scope[c["kyc"]] for c in candidates if c["kyc"] in scope}:
            cases[root].append((t, i, reason, candidates))
    with (folder / arm / "ER8.csv").open() as f:
        reports = {r["root"]: r for r in csv.DictReader(f)}
    if reports.keys() != set(scope.values()) or any(
        int(r["open_profiles"]) != len(cases.get(k, ())) for k, r in reports.items()
    ):
        raise ValueError("Queue mismatch")
    only = Counter()
    multiple = 0
    rows = []
    for k, items in sorted(cases.items()):
        multiple += any(len(c) > 1 for _, _, _, c in items)
        if len(items) == 1:
            t, i, reason, cs = items[0]
            only[reason] += 1
            rows.append(
                [
                    k,
                    t,
                    i,
                    reason,
                    len(cs),
                    reports[k]["blocked"],
                    "|".join(cs[0]["signals"]),
                    "|".join(cs[0]["conflicts"]),
                ]
            )
    if export:
        with export.open("x", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(
                [
                    "group",
                    "directory",
                    "local_id",
                    "reason",
                    "candidate_count",
                    "exposure_blocked",
                    "top_candidate_signals",
                    "top_candidate_conflicts",
                ]
            )
            writer.writerows(rows)
    return {
        "snapshot": meta["snapshot"],
        "arm": arm,
        "review": len(cases),
        "multiple_candidates": multiple,
        "one_open_profile": len(rows),
        "sole_reason": dict(only),
        "multiple_open_profiles": len(cases) - len(rows),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cohort", type=Path)
    parser.add_argument(
        "--arm", choices=["existing", "supplemented", "expanded"], default="expanded"
    )
    parser.add_argument(
        "--export", type=Path, help="New CSV for groups with just one open profile"
    )
    args = parser.parse_args()
    print(json.dumps(audit(args.cohort, args.arm, args.export), indent=2))
