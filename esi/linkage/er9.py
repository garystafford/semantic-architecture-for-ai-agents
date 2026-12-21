"""Prepare and grade conventional controls offline. Hosted execution requires explicit opt-in."""

import argparse
import csv
import json
import os
import time
from collections import Counter
from decimal import Decimal
from pathlib import Path

from .__main__ import digest, dump
from .continuation import hashes, parity
from .er9_api import BILLION, MODEL, Meter, estimate
from .er9_baseline import STUDY, read, verify
from .er9_data import COHORTS, VALIDATION, prepare_cases, render, snapshot
from .er9_policy import STAGES, compact, conventional, eligible, validate
from .grade import read_labels
from .validation import reports


def predict(cases, folder, name, meter=None, stages=STAGES):
    folder.mkdir()
    accepted = {}
    stats = {}
    for s in stages:
        t = time.monotonic()
        counts = Counter()
        calls = meter.calls if meter else 0
        cost = meter.cost if meter else 0
        with (folder / f"{s}.jsonl").open("x") as stream:
            for x in sorted(cases):
                case = cases[x]
                if x in accepted or not eligible(case, s):
                    continue
                a = meter.call(name, case, s) if meter else conventional(case, s)
                k = validate(case, s, a) if a else None
                counts["evaluated"] += 1
                if k:
                    accepted[x] = k
                print(compact({"key": x, "answer": a, "accepted": k}), file=stream)
        stats[s] = {
            "evaluated": counts["evaluated"],
            "calls": meter.calls - calls if meter else 0,
            "usage_upper_nusd": meter.cost - cost if meter else 0,
            "seconds": time.monotonic() - t,
        }
    dump(folder / "timing.json", stats)


def grade(state, cases, folder, cohort, arm, stages=STAGES, paired=None):
    truth, groups = read_labels(state.labels, state.roots, state.links)
    parity(len(groups), len(state.numbers))
    baseline_errors = {
        x for x, k in state.links.items() if k is not None and k != truth[x]
    }
    parity(len(baseline_errors), 0)
    matched = sum(k is not None for k in state.links.values())
    linkable = sum(k is not None for k in truth.values())
    accepted = {}
    result = []
    timing = read(folder / "timing.json")
    failures = []
    for s in ("ER8", *stages):
        old = len(accepted)
        raw_wrong = 0
        if s != "ER8":
            expected = {
                x for x, c in cases.items() if x not in accepted and eligible(c, s)
            }
            with (folder / f"{s}.jsonl").open() as file:
                for record in map(json.loads, file):
                    x = tuple(record["key"])
                    expected.remove(x)
                    a = record["answer"]
                    raw_wrong += int(
                        bool(
                            a
                            and a["decision"] == "match"
                            and a["candidate"] != truth[x]
                        )
                    )
                    k = validate(cases[x], s, a) if a else None
                    parity(record["accepted"], k)
                    if k:
                        accepted[x] = k
            parity(len(expected), 0)
        queue, material, blocked = render(state, accepted, folder / s, s[2:])
        current = set(queue)
        path = folder / s / f"{s}.csv"
        if s == "ER8":
            parity(digest(state.prior / "expanded" / "ER8.csv"), digest(path))
            previous = current
            held = blocked
        blocks, wrong = reports(path, groups, queue, material)
        parity(blocks, blocked)
        errors = [x for x, k in accepted.items() if k != truth[x]]
        failures.extend([s, "false_link", x, accepted[x], truth[x]] for x in errors)
        failures.extend([s, *row] for row in wrong)
        wins = losses = None
        if paired:
            with (paired / s / f"{s}.csv").open() as f:
                control = {
                    r["root"] for r in csv.DictReader(f) if int(r["open_profiles"])
                }
            wins, losses = len(control - current), len(current - control)
        n = len(groups)
        cost = timing.get(s, {}).get("usage_upper_nusd", 0) / BILLION
        added = len(accepted) - old
        row = {
            "cohort": cohort,
            "arm": arm,
            "stage": s,
            "groups": n,
            "in_review": len(queue),
            "review_rate": len(queue) / n,
            "cleared": len(previous - current),
            "profiles_pending": len(cases) - len(accepted),
            "new_links": added,
            "matched": matched + len(accepted),
            "recall": (
                (matched + len(accepted) - len(errors)) / linkable if linkable else None
            ),
            "false_links": len(errors),
            "wrong_proposals": raw_wrong,
            "blocked": len(blocks),
            "new_blocks": len(blocks - held),
            "reports_checked": n - len(blocked),
            "wrong_reports": len(wrong),
            "under_10": len(queue) * 10 < n,
            "safe": not (errors or wrong or current - previous or blocks - held),
            "wins": wins,
            "losses": losses,
            "calls": timing.get(s, {}).get("calls", 0),
            "usage_upper_usd": cost,
            "upper_cost_per_new_link": (
                cost / added if added and cost and not errors else None
            ),
        }
        result.append(row)
        previous, held = current, blocked
    dump(folder / "failures.json", failures)
    return result


def run(folder, prepared=None, meter=None):
    start = time.monotonic()
    source = Path(__file__).resolve().parent
    manifest = {
        "prior": verify(),
        "validation": hashes(VALIDATION),
        "model": MODEL,
        "implementation": {f.name: digest(f) for f in source.glob("er9*.py")},
        "protocol": digest(source.parents[1] / "docs/er9-protocol.md"),
    }
    if prepared:
        parity(manifest, read(prepared / "manifest.json"))
        parity(
            read(prepared / "complete.json")["artifacts"],
            {k: v for k, v in hashes(prepared).items() if k != "complete.json"},
        )
    dump(folder / "manifest.json", manifest)
    estimates = {}
    all_rows = []
    for name in COHORTS:
        path = folder / name
        path.mkdir()
        print(name, "verifying ER8", flush=True)
        with snapshot(name) as (db, state):
            if not prepared:
                cases = prepare_cases(db, state)
                with (path / "cases.jsonl").open("x") as stream:
                    for x in sorted(cases):
                        print(compact(cases[x]), file=stream)
                estimates[name] = estimate(cases)
                print(name, len(cases), "cases", estimates[name], flush=True)
                predict(cases, path / "conventional", name)
                predict(cases, path / "documents_only", name, stages=("ER9d",))
                rows = grade(state, cases, path / "conventional", name, "conventional")
                rows += grade(
                    state,
                    cases,
                    path / "documents_only",
                    name,
                    "documents_only",
                    ("ER9d",),
                )
            else:
                with (prepared / name / "cases.jsonl").open() as f:
                    cases = {
                        (c["table"], c["source"]["id"]): c for c in map(json.loads, f)
                    }
                parity(state.pending.keys(), cases.keys())
                predict(cases, path / "hosted", name, meter)
                rows = grade(
                    state,
                    cases,
                    path / "hosted",
                    name,
                    "hosted",
                    paired=prepared / name / "conventional",
                )
            print(
                name,
                [
                    (r["stage"], r["in_review"], r["false_links"], r["wrong_reports"])
                    for r in rows
                ],
                flush=True,
            )
            all_rows.extend(rows)
        del cases, state, db
    if not prepared:
        totals = sum(
            (Counter(v) for arm in estimates.values() for v in arm.values()), Counter()
        )
        dump(
            folder / "estimate.json",
            {
                "model": MODEL,
                "cohorts": estimates,
                "total": dict(totals),
                "expected_usd": totals["estimated_nusd"] / BILLION,
                "reserve_usd": totals["reserve_nusd"] / BILLION,
            },
        )
    with (folder / "comparison.csv").open("x", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(all_rows[0]))
        writer.writeheader()
        writer.writerows(all_rows)
    parity(manifest["prior"], verify())
    parity(manifest["validation"], hashes(VALIDATION))
    safe = all(row["safe"] for row in all_rows)
    dump(
        folder / "complete.json",
        {
            "artifacts": hashes(folder),
            "seconds": time.monotonic() - start,
            "safe": safe,
            "calls": meter.calls if meter else 0,
            "reserved_usd": meter.reserved / BILLION if meter else 0,
        },
    )
    if not safe:
        raise SystemExit("Unsafe result retained for inspection")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=["prepare", "hosted"])
    p.add_argument("folder", type=Path)
    p.add_argument("--prepared", type=Path)
    p.add_argument("--approved-usd", type=Decimal)
    args = p.parse_args()
    folder = args.folder.resolve()
    if not folder.is_relative_to(STUDY.resolve()) or folder.parent != STUDY.resolve():
        p.error("Use a new immediate subdirectory of output/er-study")
    if args.mode == "prepare":
        if args.prepared or args.approved_usd is not None:
            p.error("Offline mode takes only a new folder")
        folder.mkdir()
        run(folder)
        return
    if (
        not args.prepared
        or not args.approved_usd
        or not args.approved_usd.is_finite()
        or args.approved_usd <= 0
    ):
        p.error("Explicit approval and a frozen preparation are required")
    if not os.environ.get("OPENAI_API_KEY"):
        p.error("OPENAI_API_KEY unavailable")
    plan = read(args.prepared / "estimate.json")
    if Decimal(str(plan["reserve_usd"])) > args.approved_usd:
        p.error("Approved budget does not cover all reservations")
    from openai import OpenAI

    folder.mkdir()
    client = OpenAI(max_retries=0, timeout=60.0)
    run(folder, args.prepared, Meter(client, folder, args.approved_usd))


if __name__ == "__main__":
    main()
