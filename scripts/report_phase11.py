"""Exercise the application report and SHACL validation for every KYC root. No labels."""

import argparse
from esi.enterprise.report import assemble
from esi.semantic import node
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
import json
from multiprocessing import get_context
from pathlib import Path

from esi.enterprise.report import _AgentReads, report
from esi.enterprise.store import Snapshot


def run_batch(task):
    name, roots = task
    with Snapshot(name).open() as db:
        results = []
        for root in roots:
            reads = _AgentReads(db)
            try:
                r = report(reads, root, validate=True, agent=True)
            except ValueError as exc:
                error = str(exc)
                # Count actual graph rejections separately. Never return a number
                # from a failed graph or swallow any unrelated constraint failure.
                if not (
                    error.startswith("SHACL validation failed:")
                    and "Results (1):" in error
                    and "MinCountConstraintComponent" in error
                    and "Result Path: esi:hasRiskLimit" in error
                    and f"Focus Node: <{node('entity',root)}>" in error
                ):
                    raise
                _, extra = assemble(db, root)
                if not (
                    any(
                        e["reason"] == "missing_current_limit"
                        for e in extra["exceptions"]
                    )
                    and any(
                        e.get("directory") == "subjects" and e.get("candidate") == root
                        for e in extra["exceptions"]
                    )
                ):
                    raise
                results.append(
                    dict(
                        root=root,
                        status="graph_rejected_missing_limit",
                        members=extra["member_ids"],
                        source_evidence={},
                        reads=dict(reads.tables),
                        exception_count=len(extra["exceptions"]),
                        advisory=False,
                        totals=None,
                        subtotal=None,
                        assets=None,
                        limit=None,
                        breach=None,
                    )
                )
                continue
            status = r["status"]
            if status == "resolved_scope":
                if r["exception_count"] or r["limit_breach_usd"] is None:
                    raise ValueError("Unjustified release")
            elif status == "incomplete_review_required":
                if (
                    "exposure_usd" in r
                    or r["limit_breach_usd"] is not None
                    or not r["exception_count"]
                ):
                    raise ValueError("Failed to withhold decision")
            else:
                raise ValueError("Unknown decision")
            results.append(
                dict(
                    root=root,
                    status=status,
                    members=sorted(row["kyc_id"] for row in r["by_company"]),
                    source_evidence=dict(Counter(e["source"] for e in r["evidence"])),
                    reads=dict(reads.tables),
                    exception_count=r["exception_count"],
                    advisory="open identity concern" in r["scope_note"],
                    totals=r.get("exposure_usd"),
                    subtotal=r.get("matched_subtotal_usd"),
                    assets=r["unique_collateral_usd"],
                    limit=r["risk_limit_usd"],
                    breach=r["limit_breach_usd"],
                )
            )
        return results


def run(name, workers, out):
    with Snapshot(name).open() as db:
        manifest = json.loads((db.folder / "manifest.json").read_text())
        if manifest["profile"] != "phase11-v1" or manifest["snapshot"] != name:
            raise ValueError("Wrong source")
        roots = sorted(p["_id"] for p in db.read("parties") if p["is_parent"])
        if len(set(roots)) != 25000 or len(roots) != 25000:
            raise ValueError("Incomplete roots")
    out.mkdir(parents=True, exist_ok=False)
    tasks = [(name, roots[i : i + 100]) for i in range(0, len(roots), 100)]
    with (
        (out / "reports.jsonl").open("x") as f,
        ProcessPoolExecutor(
            max_workers=workers, mp_context=get_context("spawn")
        ) as pool,
    ):
        for j, batch in enumerate(pool.map(run_batch, tasks), 1):
            for row in batch:
                print(json.dumps(row, separators=(",", ":")), file=f)
            f.flush()
            if j == 1 or j % 10 == 0:
                print("Validated", j * 100, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", default="phase11")
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    run(args.snapshot, args.workers, args.out)
