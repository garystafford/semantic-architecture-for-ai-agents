"""Run the fixed ER6–ER8 comparison without altering any previous results."""

import argparse
import csv
import json
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from ..enterprise.store import Snapshot
from . import adjudicate, records
from .__main__ import digest, dump
from .book import Book, scopes, stages
from .evidence import build_feeds, crosswalk
from .grade import read_labels, save_decisions, score
from .inputs import Fresh, inputs
from .validation import evaluate, read_changes


def extend(resolver, book, roots, links, pending, counts):
    for stage in (6, 7, 8):
        changes = {}
        for x, (reason, ranked) in pending.items():
            result = resolver.decide(stage, x, reason, ranked)
            if result:
                changes[x] = result
        counts[str(stage)] = dict(
            Counter(trace["rule"] for _, trace in changes.values())
        )
        for x, (k, _) in changes.items():
            if links[x] is not None:
                raise ValueError("Replaced assignment")
            links[x] = k
            del pending[x]
        amounts, assets, limits, blocked, _ = book.aggregate(links, roots)
        queue = Counter()
        for x, (_, cs) in pending.items():
            affected = {roots[c["kyc"]] for c in cs if c["kyc"] in roots}
            queue.update(affected)
            if x in book.material:
                blocked.update(affected)
        yield stage, changes, len(links), queue, blocked, amounts, assets, limits


def parity(expected, actual):
    if expected != actual:
        raise ValueError(
            f"Baseline parity failed: {str(expected)[:180]} vs {str(actual)[:180]}"
        )


def hashes(path):
    return {
        str(p.relative_to(path)): digest(p)
        for p in sorted(path.rglob("*"))
        if p.is_file()
    }


def run(db, out, prior, model, weights):
    start = time.monotonic()

    def progress(msg):
        print(db.name, msg, round(time.monotonic() - start, 2), flush=True)

    previous = None
    if prior:
        previous = json.loads((prior / "summary.json").read_text())
    if isinstance(db, Fresh):
        seed, numbers = db.seed, db.numbers
        labels = out / "evaluation.jsonl"
        index = out / "er0.jsonl"
    else:
        meta = json.loads((db.folder / "manifest.json").read_text())
        seed, numbers = meta["seed"], range(meta["groups"])
        parity(meta["counts"], db.counts())
        labels = db.folder / "evaluation.jsonl"
        index = db.folder / "resolution.sqlite"
        parity(previous["ER0_sha256"], digest(index))
    people = {p["_id"]: p for p in db.read("parties")}
    roots = scopes(db, people)
    base, reviews, anchors = inputs(db, people, index)
    baseline = digest(index)
    if prior:
        parity(previous["seed"], seed)
        parity(previous["ER0_sha256"], baseline)
    progress("ER0 parity")
    book = Book(db, base)
    ctx = adjudicate.context(db, people, reviews, anchors)
    if prior:
        feed = prior / "evidence.sqlite"
        parity(previous["evidence_sha256"], digest(feed))
        proofs = records.verified(feed)
    else:
        feed = out / "evidence.sqlite"
        build_feeds(feed, seed, numbers)
        proofs = crosswalk(feed, people, base)
    baseline_dir = out / "replay"
    baseline_dir.mkdir()
    for name, evidence in [("existing", {}), ("supplemented", proofs)]:
        path = baseline_dir / name
        path.mkdir()
        save_decisions(
            path, stages(book, roots, base, reviews, anchors, evidence, model), roots
        )
        if prior:
            for p in path.iterdir():
                parity(digest(prior / name / p.name), digest(p))
    progress("ER0–ER5 replay")
    extra = out / "records.jsonl"
    stats = records.expanded(extra, seed, numbers, reviews)
    filings, archives = adjudicate.load_records(extra, people)
    progress("filings and archives")
    arms = {
        "existing": ({}, set(), {}),
        "supplemented": (proofs, set(), {}),
        "expanded": (proofs, filings, archives),
    }
    traces = {}
    for arm, obs in arms.items():
        path = out / arm
        path.mkdir()
        replay = baseline_dir / ("supplemented" if arm == "expanded" else arm)
        pending = reviews.copy()
        links = base.copy()
        for _, x, k, _ in read_changes(replay):
            del pending[x]
            links[x] = k
        resolver = adjudicate.Resolver(
            people, ctx, weights, anchors, book.neighbors, *obs
        )
        traces[arm] = {}
        save_decisions(
            path, extend(resolver, book, roots, links, pending, traces[arm]), roots
        )
        progress(arm + " saved")
    # Grading starts only once all predictions are on disk.
    if prior:
        parity(previous["labels_sha256"], digest(labels))
    truth, groups = read_labels(labels, roots, base)
    parity(len(numbers), len(groups))
    old = {}
    for name in ("existing", "supplemented"):
        old[name] = score(baseline_dir / name, base, reviews, truth, groups)
        if prior:
            parity(previous["arms"][name], old[name])
    results = {}
    for arm in arms:
        name = "supplemented" if arm == "expanded" else arm
        results[arm] = evaluate(
            out / arm,
            baseline_dir / name,
            old[name][-1],
            base,
            reviews,
            roots,
            truth,
            groups,
            book.material,
        )
    parity(baseline, digest(index))
    dump(
        out / "summary.json",
        {
            "snapshot": db.name,
            "seed": seed,
            "ER0_sha256": baseline,
            "labels_sha256": digest(labels),
            "evidence_sha256": digest(feed),
            "records_sha256": digest(extra),
            "counts": stats,
            "methods": traces,
            "arms": results,
            "seconds": time.monotonic() - start,
        },
    )
    progress("graded")
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--prior", type=Path, default=Path("output/er-study/v1"))
    parser.add_argument(
        "--snapshots",
        nargs="+",
        choices=["bank", "holdout", "fresh", "replication", "pilot"],
        default=["bank", "holdout", "fresh", "replication"],
    )
    args = parser.parse_args()
    start = time.monotonic()
    path = args.directory.resolve()
    prior = args.prior.resolve()
    if path.is_relative_to(prior):
        raise ValueError("Choose a directory outside the baseline")
    path.mkdir(parents=True)
    frozen = hashes(prior)
    parity(
        json.loads((prior / "complete.json").read_text())["comparison"],
        frozen["comparison.csv"],
    )
    code = Path(__file__).resolve().parents[1]
    files = {str(p.relative_to(code)): digest(p) for p in sorted(code.rglob("*.py"))}
    for f, h in json.loads((prior / "run.json").read_text())["source"].items():
        parity(h, files[f])
    protocol = code.parent / "docs/er-protocol-v2.md"
    dump(
        path / "run.json",
        {
            "utc": datetime.now(timezone.utc).isoformat(),
            "source": files,
            "protocol": digest(protocol) if protocol.exists() else None,
            "prior": frozen,
            "snapshots": args.snapshots,
        },
    )
    model = json.loads((prior / "model.json").read_text())
    weights = records.train_sources()
    dump(path / "weights.json", weights)
    safe = True
    with (path / "comparison.csv").open("x", newline="") as stream:
        writer = None
        for name in args.snapshots:
            out = path / name
            out.mkdir()
            previous = prior / name if name in ("bank", "holdout", "fresh") else None
            if name in ("bank", "holdout"):
                with Snapshot(name).open() as db:
                    rows = run(db, out, previous, model, weights)
            else:
                seed, count = {
                    "fresh": (314159, 2000),
                    "replication": (161803, 2000),
                    "pilot": (2027, 100),
                }[name]
                db = Fresh(out, seed, count)
                db.name = name
                rows = run(db, out, previous, model, weights)
            for arm, entries in rows.items():
                if writer is None:
                    writer = csv.DictWriter(
                        stream, fieldnames=["snapshot", "arm", *entries[0]]
                    )
                    writer.writeheader()
                for row in entries:
                    safe &= row["safe"]
                    writer.writerow({"snapshot": name, "arm": arm, **row})
                print(
                    name,
                    arm,
                    [
                        (r["identity_review"], r["false_links"], r["wrong_reports"])
                        for r in entries
                    ],
                    flush=True,
                )
            stream.flush()
    parity(frozen, hashes(prior))
    dump(
        path / "complete.json",
        {
            "seconds": time.monotonic() - start,
            "comparison": digest(path / "comparison.csv"),
            "safe": safe,
            "prior_unchanged": True,
        },
    )
    if not safe:
        raise SystemExit("Unsafe result. See preserved failures.")


if __name__ == "__main__":
    main()
