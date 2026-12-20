"""Offline planning only. No network, credentials, model calls or file writes."""

import csv
import hashlib
import json
from collections import Counter
from decimal import Decimal
from pathlib import Path

HERE = Path(__file__).resolve().parent
PILOT = Path("output/three-way/pilot-001")
ARMS = ("semantic", "ontology")
REPEATS = 3
# USD per million tokens, standard short context. Verify again before authorization.
INPUT = Decimal("0.10")
OUTPUT = Decimal("0.50")
CACHED = Decimal("0.01")


def check(ok, message):
    if not ok:
        raise ValueError(message)


def read(name):
    return json.loads((PILOT / name).read_text())


def usd(inputs, outputs, cached=0):
    return ((inputs - cached) * INPUT + outputs * OUTPUT + cached * CACHED) / 1_000_000


def estimate():
    with (HERE / "cases.csv").open(encoding="utf-8", newline="") as f:
        design = list(csv.DictReader(f))
    keys = {f"T{i}-{k}" for i in range(1, 7) for k in "PBND"}
    check(
        len(design) == len(keys) and {d["case_id"] for d in design} == keys,
        "Case matrix drift",
    )
    check(
        all(
            None not in d
            and all(d.values())
            and (d["role"] == "limited") == d["case_id"].endswith("-D")
            for d in design
        ),
        "Malformed case",
    )
    summary = read("summary.json")
    manifest = read("manifest.json")
    check(
        summary["status"] == "complete" and summary["recorded"] == 270,
        "Incomplete pilot",
    )
    check(
        manifest["estimate"]["model"] == "gpt-6-luna"
        and manifest["estimate"]["effort"] == "low",
        "Model drift",
    )
    traces = [read(p.name) for p in PILOT.glob("attempt-*.json")]
    observed = Counter((r["case"], r["repetition"], r["arm"]) for r in traces)
    check(
        observed == Counter(tuple(x) for x in manifest["order"])
        and len(observed) == 270,
        "Duplicate or missing pilot execution",
    )
    for arm in (*ARMS, "sql"):
        selected = [r for r in traces if r["arm"] == arm]
        calls = [q for r in selected for q in r["requests"]]
        stats = summary["arms"][arm]
        check(
            len(selected) == stats["attempts"] == 90
            and sum(r["grade"]["passed"] for r in selected) == stats["passed"]
            and len(calls) == stats["requests"]
            and all(q["status"] == "completed" for q in calls)
            and all(
                sum(q[k] for q in calls) == stats["tokens"][k]
                for k in ("inputs", "outputs", "cached")
            ),
            "Pilot totals mismatch",
        )
    relevant = [r for r in traces if r["arm"] in ARMS]
    check(len(relevant) == 180, "Calibration mismatch")
    usage = [q for r in relevant for q in r["requests"]]
    inputs, outputs, cached = (
        sum(q[k] for q in usage) for k in ("inputs", "outputs", "cached")
    )
    count = len(design) * len(ARMS) * REPEATS
    factor = Decimal(count) / len(relevant)
    print(
        f"{len(design)} questions x {len(ARMS)} implementations x {REPEATS} repeats = {count} live executions"
    )
    print(
        f"Maximum {count * 8} requests. No paid implementation, grading or training calls."
    )
    print(
        f"Calibration: {len(relevant)} executions, {len(usage)} requests, {inputs:,} input ({cached:,} cached), {outputs:,} output"
    )
    print(f"Pilot mix including cache: ${usd(inputs, outputs, cached)*factor:.6f}")
    print(f"Pilot mix without cache:   ${usd(inputs, outputs)*factor:.6f}")
    for title, i, o in (("Planning", 10000, 600), ("Stress", 25000, 1400)):
        print(
            f"{title}: ${count * usd(i, o):.4f} ({i:,} input + {o:,} output per execution)"
        )
    print(f"Proposed cap $0.55. Reserve ${usd(272000, 2200):.5f} before each request.")
    print(
        "Case matrix SHA-256:",
        hashlib.sha256((HERE / "cases.csv").read_bytes()).hexdigest(),
    )


if __name__ == "__main__":
    estimate()
