"""Audit saved ER5 queues independently of the matching pipeline. Run from the project root."""

import argparse
import csv
import hashlib
import json
import sqlite3
from collections import Counter
from contextlib import closing
from pathlib import Path


def verify_file(path, expected):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    if h.hexdigest() != expected:
        raise ValueError(f"Unexpected input digest for {path}")


def pending(index):
    if index.suffix == ".jsonl":
        with index.open() as file:
            for t, i, status, _, reason, cs in map(json.loads, file):
                if status == "review":
                    yield (t, i), reason, cs
    else:
        with closing(
            sqlite3.connect(index.resolve().as_uri() + "?mode=ro", uri=True)
        ) as db:
            for t, i, r, c in db.execute(
                "SELECT directory,local_id,reason,candidates FROM decisions WHERE status='review'"
            ):
                yield (t, i), r, json.loads(c)


def audit(folder):
    s = json.loads((folder / "summary.json").read_text())
    fresh = s["snapshot"] == "fresh"
    source = folder if fresh else Path("output/enterprise") / s["snapshot"]
    index = source / ("er0.jsonl" if fresh else "resolution.sqlite")
    labels = source / "evaluation.jsonl"
    verify_file(index, s["ER0_sha256"])
    verify_file(labels, s["labels_sha256"])
    scope = {}
    truth = {}
    with labels.open() as file:
        for item in map(json.loads, file):
            g = item["group"]
            scope.update((k, g["root"]) for k in g["members"])
            truth.update(((t, i), k) for t, i, k, _ in item["links"])
    reviews = {}
    veto = set()
    for key, reason, cs in pending(index):
        roots = {scope[c["kyc"]] for c in cs if c["kyc"] in scope}
        conflict = reason == "contradictory_evidence"
        if conflict or reason == "ambiguous" or len(cs) != 1 or cs[0]["conflicts"]:
            veto.add(key)
        reviews[key] = (roots, conflict, tuple(cs[0]["conflicts"]) if cs else ())
    output = {}
    for arm, rows in s["arms"].items():
        unresolved = reviews.copy()
        with (folder / arm / "changes.jsonl").open() as file:
            for stage, t, i, k, _ in map(json.loads, file):
                key = t, i
                if not k or truth[key] != k or key in veto or not 1 <= stage <= 4:
                    raise ValueError(f"Invalid promotion for {key}")
                del unresolved[key]
        conflicts = set()
        other = set()
        fields = Counter()
        queue = Counter()
        for roots, conflict, signals in unresolved.values():
            queue.update(roots)
            (conflicts if conflict else other).update(roots)
            if conflict:
                fields.update(signals)
        seen = set()
        with (folder / arm / "ER5.csv").open() as file:
            for r in csv.DictReader(file):
                k = r["root"]
                if k in seen or queue[k] != int(r["open_profiles"]):
                    raise ValueError(f"Inconsistent queue for {k}")
                seen.add(k)
        if (
            seen != set(scope.values())
            or len(queue) != rows[-1]["identity_review"]
            or len(unresolved) != rows[-1]["reviews"]
        ):
            raise ValueError("Inconsistent coverage")
        output[arm] = {
            "groups": len(seen),
            "review": len(queue),
            "conflicts_only": len(conflicts - other),
            "both": len(conflicts & other),
            "other_only": len(other - conflicts),
            "conflict_fields_by_profile": dict(fields),
            "groups_with_any_veto": len(set().union(*(reviews[k][0] for k in veto))),
            "groups_if_all_conflicts_fixed": len(other),
        }
    return output


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("cohort", type=Path)
    print(json.dumps(audit(p.parse_args().cohort), indent=2))
