"""Run a frozen, paired comparison without writing to operational databases or ER0."""

import argparse
import csv
import hashlib
import json
import platform
import time
from datetime import datetime, timezone
from pathlib import Path

from ..enterprise.store import Snapshot
from .book import Book, scopes, stages
from .evidence import build_feeds, crosswalk
from .grade import floor_counts, read_labels, save_decisions, score
from .inputs import Fresh, inputs
from .model import fit


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def dump(path, data):
    path.write_text(json.dumps(data, indent=2) + "\n")


def run(db, path, model):
    start = time.monotonic()

    def progress(step):
        print(db.name, step, round(time.monotonic() - start, 2), "seconds", flush=True)

    if isinstance(db, Fresh):
        seed, numbers = db.seed, db.numbers
        labels = path / "evaluation.jsonl"
        baseline = path / "er0.jsonl"
    else:
        manifest = json.loads((db.folder / "manifest.json").read_text())
        seed, numbers = manifest["seed"], range(manifest["groups"])
        if manifest["counts"] != db.counts():
            raise ValueError("Counts changed")
        labels = db.folder / "evaluation.jsonl"
        baseline = db.folder / "resolution.sqlite"
    before = digest(baseline) if baseline.exists() else None
    people = {r["_id"]: r for r in db.read("parties")}
    roots = scopes(db, people)
    base, reviews, anchors = inputs(db, people, baseline)
    progress("ER0 verified")
    book = Book(db, base)
    progress("products and contracts loaded")
    feedpath = path / "evidence.sqlite"
    build_feeds(feedpath, seed, numbers)
    evidence = crosswalk(feedpath, people, base)
    progress("simulated registry and onboarding crosswalk built")
    arms = {"existing": {}, "supplemented": evidence}
    for name, feed in arms.items():
        out = path / name
        out.mkdir()
        save_decisions(
            out, stages(book, roots, base, reviews, anchors, feed, model), roots
        )
        progress(name + " ER0-ER5 saved")
    links, groups = read_labels(labels, roots, base)
    if len(groups) != len(numbers):
        raise ValueError("Missing group labels")
    result = {arm: score(path / arm, base, reviews, links, groups) for arm in arms}
    if result["existing"][0] != result["supplemented"][0]:
        raise ValueError("Different baselines")
    if not isinstance(db, Fresh):
        v = json.loads((db.folder / "verification.json").read_text())
        r = result["existing"][0]
        if "groups_with_review_candidates" not in v:
            # Earlier pilot manifests only recorded profile totals.
            from contextlib import closing

            from ..enterprise.resolve import open_index

            with closing(open_index(db)) as idx:
                ids = {
                    row[0] for row in idx.execute("SELECT DISTINCT kyc FROM concerns")
                }
            v["groups_with_review_candidates"] = sum(
                bool(ids.intersection(g["members"])) for g in groups.values()
            )
        if [r["matched"], r["reviews"], r["false_links"], r["identity_review"]] != [
            v["identity"]["matched"],
            v["identity"]["review"],
            v["identity"]["false_links"],
            v["groups_with_review_candidates"],
        ]:
            raise ValueError("Baseline counts differ")
    after = digest(baseline)
    if before and before != after:
        raise ValueError("Baseline modified")
    dump(
        path / "summary.json",
        {
            "snapshot": db.name,
            "seed": seed,
            "profile_reasons_by_affected_group": floor_counts(roots, reviews),
            "ER0_sha256": after,
            "labels_sha256": digest(labels),
            "evidence_sha256": digest(feedpath),
            "seconds": time.monotonic() - start,
            "arms": result,
        },
    )
    progress("graded")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "directory", type=Path, help="A new directory for immutable experiment results"
    )
    parser.add_argument("--snapshots", nargs="+", default=["bank", "holdout", "fresh"])
    args = parser.parse_args()
    path = args.directory
    path.mkdir(parents=True)
    code = Path(__file__).resolve().parents[1]
    dump(
        path / "run.json",
        {
            "utc": datetime.now(timezone.utc).isoformat(),
            "python": platform.python_version(),
            "snapshots": args.snapshots,
            "source": {
                str(p.relative_to(code)): digest(p) for p in sorted(code.rglob("*.py"))
            },
        },
    )
    model = fit()
    dump(path / "model.json", model)
    with (path / "comparison.csv").open("x", newline="") as f:
        writer = None
        for name in args.snapshots:
            if name != "fresh":
                db = Snapshot(name)
            folder = path / name
            folder.mkdir()
            if name == "fresh":
                r = run(Fresh(folder), folder, model)
            else:
                with db.open():
                    r = run(db, folder, model)
            for arm, rows in r.items():
                if not writer:
                    writer = csv.DictWriter(f, fieldnames=["snapshot", "arm", *rows[0]])
                    writer.writeheader()
                for row in rows:
                    writer.writerow(dict(snapshot=name, arm=arm, **row))
                print(
                    name,
                    arm,
                    [
                        (
                            d["stage"],
                            d["identity_review"],
                            d["exposure_blocked"],
                            d["false_links"],
                            d["wrong_reports"],
                        )
                        for d in rows
                    ],
                    flush=True,
                )
            f.flush()
    dump(
        path / "complete.json",
        {
            "finished_utc": datetime.now(timezone.utc).isoformat(),
            "comparison": digest(path / "comparison.csv"),
        },
    )


if __name__ == "__main__":
    main()
