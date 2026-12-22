"""Produce a small allowlisted verification receipt from the completed local audit."""

import json
from pathlib import Path

from esi.harbor.book_source import ensure
from esi.harbor.source import digest, sha
from scripts.full_release import BOOK, ROOT


def read(p):
    return json.loads(p.read_text())


def gib(s):
    size = s.split(" / ")[0]
    for unit, scale in (
        ("GiB", 1),
        ("MiB", 1 / 1024),
        ("KiB", 1 / 1048576),
        ("B", 1 / 1073741824),
    ):
        if size.endswith(unit):
            return float(size[: -len(unit)]) * scale
    raise ValueError("Unexpected Docker unit")


def receipt():
    work = ROOT / (ROOT / "active").read_text().strip()
    key = read(work / "current")["id"]
    bundle = read(work / (key + ".json"))
    checks = read(work / "reconciliation.json")
    source = read(BOOK / "manifest.json")
    ensure(
        digest(bundle) == key == checks["release"]
        and sha(BOOK / "manifest.json") == bundle["portfolio"]["manifest"],
        "Receipt mismatch",
    )
    ensure(
        all(
            sha(Path(name)) == expected
            for name, expected in bundle["implementation"].items()
        ),
        "Build changed",
    )
    expected = read(ROOT / "independent.json")
    published = read(ROOT / (ROOT / "published").read_text().strip() / "ready.json")
    ensure(
        expected["instrument_digest"]
        == checks["checks"]["MCP"]["instruments"]
        == checks["checks"]["REST"]["instruments"],
        "Mismatched instrument sets",
    )
    steps = [
        json.loads(line)
        for line in (work / "activations.jsonl").read_text().splitlines()
    ]
    ensure(
        [s["step"] for s in steps] == ["REST", "rollback", "MCP"]
        and steps[0]["release"] == steps[2]["release"] == key != steps[1]["release"],
        "No completed rehearsal",
    )
    evidence = {}
    for interface in ["REST", "MCP"]:
        saved = read(work / (interface + ".json"))
        out = saved["output"]
        ref = out.pop("evidence_ref")
        audit = read(work / "audit" / (ref + ".json"))
        ensure(
            audit["release"] == key
            and audit["transport"] == interface
            and audit["outcome"] == "permitted",
            "No matching audit event",
        )
        if interface == "REST":
            report = out
        else:
            ensure(out == report, "Transport mismatch")
        evidence[interface] = {
            "seconds": round(saved["seconds"], 3),
            "source_operations": len(audit["native"]),
            "native_systems": sorted({q["system"] for q in audit["native"]}),
            "sparql_rows": [
                {"endpoint": q["dataset"], "rows": q["count"]} for q in audit["sparql"]
            ],
            "shacl_batches": audit["financial_batches"],
            "audit_stream_sha256": audit["evidence_sha256"],
        }
    series = [json.loads(s) for s in (work / "stats.jsonl").read_text().splitlines()]
    sampled = {}
    for role in ["ontology", "semantic"]:
        samples = [
            gib(c["MemUsage"])
            for item in series
            for c in item["containers"]
            if c["Name"].endswith("-" + role + "-1")
        ]
        sampled[role] = {
            "samples": len(samples),
            "max_sampled_gib": round(max(samples), 3),
        }
    return {
        "snapshot": source["snapshot"],
        "seed": source["seed"],
        "as_of": source["as_of"],
        "bundle": key,
        "application_files": len(bundle["implementation"]),
        "source_manifest": published["manifest"],
        "identity_index": published["index"],
        "graph": published["graph"],
        "group_graph": bundle["graph"],
        "sources": {t: v["count"] for t, v in source["tables"].items()}
        | {"postings": source["postings"]},
        "full_book": report,
        "control_components_usd": expected["known_components_usd"],
        "matched_instruments": expected["instrument_digest"],
        "matched_allocations": checks["checks"]["REST"]["allocations"],
        "evidence_counts_per_request": checks["checks"]["REST"]["counts"],
        "unresolved_local_ids": expected["unresolved_by_usage"],
        "denied": checks["denied"],
        "activation_sequence": steps,
        "requests": evidence,
        "sampled_container_memory": sampled,
    }


if __name__ == "__main__":
    print(json.dumps(receipt(), sort_keys=True, indent=2))
