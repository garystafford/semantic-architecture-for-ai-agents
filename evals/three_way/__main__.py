"""Run from the project root. The default operation is offline."""

import argparse
import hashlib
import json
import platform
import subprocess
from dataclasses import asdict
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

from .cases import cases
from .check import qualify
from .snapshot import Snapshot, digest, load, require
from .study import (
    Budget,
    MAX_BUDGET,
    NANO,
    RATES,
    StopStudy,
    estimate,
    execute,
    schedule,
    summary,
)

HERE = Path(__file__).resolve().parent
FROZEN = "5a9af37cab179b38156e3e1109abecb1c7d9283429f6ade038b698e2e06b6a44"
BASELINE = "a67c89045c125ee72650ecb9a7eb96ec60a251fb"
OUT = Path("output/three-way")


def fingerprint():
    files = [
        *HERE.glob("*.py"),
        *Path("esi").rglob("*.py"),
        *Path("esi").glob("*.ttl"),
        *Path("evals/meridian/fixtures").glob("*.json"),
    ]
    return {
        str(p.relative_to(HERE)) if p.parent == HERE else str(p): hashlib.sha256(
            p.read_bytes()
        ).hexdigest()
        for p in sorted(files)
    }


def write(path, obj):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, indent=2, sort_keys=True) + "\n")
    tmp.replace(path)


def qualify_snapshot(data):
    require(digest(data) == FROZEN, "Snapshot fingerprint changed. Do not mix runs.")
    return {
        **qualify(data),
        "sha256": FROZEN,
        "entities": len(data["entities"]),
        "facts": len(data["facts"]),
        "sources": data["sources"],
    }


def run(data, cap, client, folder):
    budget = Budget(cap)
    protocol = qualify_snapshot(data)
    folder.mkdir(parents=True, exist_ok=False)
    order = list(schedule())
    manifest = dict(
        protocol=protocol,
        baseline_commit=BASELINE,
        code=fingerprint(),
        git_head=subprocess.check_output(
            ["git", "rev-parse", "HEAD"], text=True
        ).strip(),
        python=platform.python_version(),
        started_utc=datetime.now(timezone.utc).isoformat(),
        estimate=estimate(),
        prices_nano=RATES,
        budget_nano=cap,
        order=[(c.key, rep, arm) for c, rep, arm in order],
    )
    write(folder / "manifest.json", manifest)
    write(folder / "oracle.json", [asdict(c) for c in cases()])
    write(folder / "snapshot.json", data)
    status = "interrupted"
    try:
        for c, rep, arm in order:
            execute(
                c,
                rep,
                arm,
                data,
                client,
                budget,
                folder / f"attempt-{c.key}-{rep}-{arm}.json",
            )
        status = "complete"
    except StopStudy as exc:
        status = str(exc)
    finally:
        records = [
            json.loads(p.read_text()) for p in sorted(folder.glob("attempt-*.json"))
        ]
        report = dict(
            status=status,
            planned=len(order),
            recorded=len(records),
            spent_usd=budget.used / NANO,
            **summary(records),
        )
        if status != "complete":
            report["contrasts"] = None
        write(folder / "summary.json", report)
        print(
            folder, status, len(records), "records", budget.used / NANO, "USD estimated"
        )
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "mode",
        choices=["estimate", "check", "verify-db", "live"],
        nargs="?",
        default="estimate",
    )
    parser.add_argument("--approved-usd", type=Decimal)
    args = parser.parse_args()
    if args.mode == "live":
        if (
            args.approved_usd is None
            or not 0 < args.approved_usd <= Decimal(MAX_BUDGET) / NANO
        ):
            parser.error("Provide the approved USD cap, up to 1.25.")
        from openai import OpenAI

        with OpenAI(
            max_retries=0, timeout=90.0, base_url="https://api.openai.com/v1"
        ) as client:
            report = run(
                load(), int(args.approved_usd * NANO), client, OUT / "pilot-001"
            )
            if report["status"] != "complete":
                raise SystemExit(1)
        return
    if args.mode == "estimate":
        result = estimate()
    elif args.mode == "verify-db":
        with Snapshot().open() as db:
            result = qualify_snapshot(load(db))
    else:
        result = qualify_snapshot(load())
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
