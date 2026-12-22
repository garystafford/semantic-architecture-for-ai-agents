"""Read-only evidence bindings and coverage status. No deployment or model action."""

import gzip
import json
import os
import sys
from pathlib import Path

from esi.harbor.source import sha
from hc16.contract import FIELDS, MONTHS, REGISTERS, canonical, digest, require
from hc16.native import fingerprint, root
from scripts.h16_cases import cases
from scripts.h16_generate import build, reference_rows
from scripts.h16_load import omit_observations


def read(path):
    return json.loads(path.read_bytes())


def inspect(bundle, contrasts, run, regenerate=False):
    os.umask(0o077)
    work = root() / "private" / run
    work.mkdir()
    data = root() / "bundles" / bundle
    manifest = read(data / "manifest.json")
    mid = sha(data / "manifest.json")
    require(sha(data / "graph.nq.gz") == manifest["graph"], "graph drift")
    pins = {}
    for name, v in manifest["releases"].items():
        m = read(data / (name + ".json"))
        require(
            v["manifest"] == digest(m) and v["index"] == sha(data / (name + ".sqlite")),
            "release drift",
        )
        controls = root() / "private" / name
        source = read(controls / "source-config.json")
        require(
            set(m["parts"]) == {str(i) for i in range((source["scale"] + 124) // 125)},
            "partition universe changed",
        )
        declared = {"declared_gaps": {}, "entry_controls": {}}
        for key, obs in m["parts"].items():
            require(
                obs == read(controls / (key + ".control")),
                "omitted or changed partition",
            )
            contracts = read(controls / (key + ".issued"))
            require(
                set(obs) == set(FIELDS) and contracts == {k: obs[k] for k in REGISTERS},
                "issuance drift",
            )
            if regenerate:
                j = int(key) * 125
                tables = build(
                    j, min(125, source["scale"] - j), source["seed"], source["domain"]
                )
                gaps = m.get("declared_gaps", {}).get(key, [])
                if gaps:
                    contracts = build(
                        j,
                        min(125, source["scale"] - j),
                        source["seed"],
                        source["domain"],
                    )
                    omit_observations(contracts, tables, declared, key, gaps)
                if not j:
                    tables["fx"] = reference_rows()
                require(
                    {k: fingerprint(tables[k]) for k in FIELDS} == obs,
                    "regeneration drift " + key,
                )
            if int(key) % 50 == 0:
                print(name, key, flush=True)
        if regenerate:
            require(
                all(digest(declared[k]) == digest(m.get(k, {})) for k in declared),
                "declared omissions or sequence evidence changed",
            )
        pins[name] = {
            d: digest([mid, name, v["manifest"], v["index"], manifest["graph"], d, d])
            for d in MONTHS
        }
    (work / "pins.json").write_text(canonical(pins))
    records = {}
    total = 0
    for family, variants in cases().items():
        folder = root() / "private" / contrasts / family
        entries = read(folder / "manifest.json")
        require(set(entries) == set(variants), "incomplete case inventory")
        summary = {
            "planned": len(variants),
            "native_structural_pass": 0,
            "structural_rejections": 0,
            "interfaces": {},
        }
        for v, ent in entries.items():
            with gzip.open(folder / (v + ".json.gz")) as f:
                rows = json.load(f)
            require(digest(rows) == ent["digest"], "contrast drift")
            checked = ent["structural_check"] == "passed"
            summary[
                "native_structural_pass" if checked else "structural_rejections"
            ] += 1
            total += 1
            require(set(ent["channels"]) == {"REST", "MCP"}, "missing interface")
            summary["interfaces"][v] = {}
            for channel in ("REST", "MCP"):
                proof = folder / (v + "." + channel + ".receipt.json")
                state = "unverified"
                if proof.exists():
                    receipt = read(proof)
                    require(
                        receipt["channel"] == channel
                        and receipt["variant_digest"] == ent["digest"]
                        and receipt["manifest"] == mid
                        and receipt.get("reviewer")
                        and receipt.get("expected")
                        and receipt.get("observed")
                        and receipt.get("rendered")
                        and receipt.get("actions"),
                        "incomplete channel evidence",
                    )
                    state = receipt["state"]
                summary["interfaces"][v][channel] = state
        records[family] = summary
    report = {
        "manifest": mid,
        "recreated": regenerate,
        "cases": total,
        "source_sha": sha(Path("scripts/h16_generate.py")),
        "families": records,
        "all_variants_accepted": all(
            state == "verified"
            for s in records.values()
            for r in s["interfaces"].values()
            for state in r.values()
        ),
    }
    (work / "coverage.json").write_text(canonical(report))
    print(
        "Inventory and pins verified",
        len(pins),
        len(pins) * len(MONTHS),
        total,
        "every business contrast accepted",
        report["all_variants_accepted"],
    )
    return report


if __name__ == "__main__":
    result = inspect(*sys.argv[1:4], regenerate="--rebuild" in sys.argv)
    if "--require-complete" in sys.argv:
        require(result["all_variants_accepted"], "unverified or failed contrasts")
