"""Build a non-identifying validation receipt without moving private traces."""

import json
import sys
from collections import Counter
from pathlib import Path

from esi.harbor.source import sha
from hc16.contract import require
from hc16.native import root


def read(p):
    return json.loads(p.read_text())


def collect(bank, book, movements, attestation):
    home = root()
    manifest = home / "bundles" / bank / "manifest.json"
    public = read(manifest)
    full = read(home / book / "summary.json")["full_book"]
    corpus = read(home / "private" / attestation / "coverage.json")
    require(
        sha(manifest)
        == corpus["manifest"]
        == read(home / "candidate-ready.json")["manifest"],
        "deployment drift",
    )
    require(full["graph_version"] == public["graph"], "graph drift")
    source = full["release"]
    release = read(manifest.parent / (source + ".json"))
    require(
        full["inventory_version"] == public["releases"][source]["manifest"],
        "mixed inventory",
    )
    controls = home / "private" / source
    amounts = read(controls / "reconciliation.json")
    distribution = read(controls / "verification1" / "distributions.json")
    require(
        distribution["attributed_usd"] == full["attributed"]
        and full["unassigned_usd"] == distribution["counts"]["unassigned_usd"],
        "different attribution",
    )
    require(
        full["attributed"] + full["unassigned_usd"]
        == amounts["book_usd"][full["as_of"]]
        == full["book_usd"],
        "unbalanced reconciliation",
    )

    def channel_counts(family):
        return {
            channel: dict(
                Counter(item[channel] for item in family["interfaces"].values())
            )
            for channel in ("REST", "MCP")
        }

    receipts = {
        "manifest": sha(manifest),
        "source": source,
        "close": full["as_of"],
        "coverage": full["status"],
        "full_book": full,
        "native_counts": release["counts"],
        "classification": {
            k: amounts[k]
            for k in ("complete_country_activity_pairs", "dimensions_with_six_grades")
        },
        "controls": amounts["native"],
        "contrasts": distribution["counts"],
        "synthetic_validation": {
            "variants": corpus["cases"],
            "all_variants_accepted": corpus["all_variants_accepted"],
            "families": {
                k: {
                    "planned": v["planned"],
                    "native_structural_pass": v["native_structural_pass"],
                    "structural_rejections": v["structural_rejections"],
                    "interface_status": channel_counts(v),
                }
                for k, v in corpus["families"].items()
            },
        },
        "paid_calls": 0,
        "scored_study": False,
    }
    if movements:
        movement = read(home / movements / "summary.json")["all_movements"]
        require(
            movement["customers"] == amounts["native"]["movement_customers"]
            and movement["shared"] == amounts["native"]["shared_customers"],
            "movement drift",
        )
        receipts["servicing_mcp"] = movement
    artifacts = [
        "candidate-ready.json",
        "validation-candidate.log",
        "book-candidate.log",
        "distribution.log",
        "plan-ui.log",
        "direct-review.log",
        "roles-retest.log",
        "regression-final.log",
        "browser-repaired.log",
        "reviewer-repaired.log",
        "host-regression.log",
        "coverage-gate.log",
    ]
    if movements:
        artifacts.append("movements-candidate.log")
    receipts["receipt_digests"] = {k: sha(home / k) for k in artifacts}
    files = [
        *Path("hc16").glob("*.py"),
        Path("hc16/analytics.ttl"),
        Path("compose.knowledge-platform.yaml"),
        Path("compose.data-sources.yaml"),
        Path("scripts/deploy.py"),
        *(p for p in Path("deployment").rglob("*") if p.is_file()),
        Path("demo/analyst.py"),
        Path("demo/analyst.html"),
    ]
    receipts["code"] = {str(f): sha(f) for f in sorted(files)}
    return receipts


if __name__ == "__main__":
    receipts = collect(*sys.argv[1:])
    Path("docs/harbor-v16-receipt.json").write_text(
        json.dumps(receipts, indent=2, sort_keys=True) + "\n"
    )
