"""Verify the fixed half-inventory and publish isolated, source-native validation releases."""

import gzip
import json
import os
import sys
from collections import Counter
from pathlib import Path

from hc16.contract import FIELDS, canonical, digest, require
from hc16.native import fingerprint, root
from scripts.h16_cases import D, cases, observations
from scripts.h16_load import main as load
from scripts.h16_proof import Proof
from scripts.h16_publish import publish, verify

BASE = Path("output/v16/private/contrasts2")
LIST = Path("docs/harbor-v16-half.txt")
HOME = Path("output/v16/half1")


def convert(d):
    return {t: [tuple(row[k] for k in fs) for row in d[t]] for t, fs in FIELDS.items()}


def read(f, v):
    with gzip.open(BASE / f / (v + ".json.gz")) as handle:
        return json.load(handle)


def inventory():
    rows = {}
    data = {}
    for line in LIST.read_text().splitlines():
        f, *vs = line.split()
        entries = json.loads((BASE / f / "manifest.json").read_text())
        for v in vs:
            entry = entries[v]
            key = f + "." + v
            require(key not in rows and v in cases()[f], "selection")
            d = read(f, v)
            require(
                digest(d) == entry["digest"] == digest(observations(f, v)), "pack drift"
            )
            table = convert(d)
            mismatch = [
                t
                for t in FIELDS
                if fingerprint(table[t]) != entry["expected_inventory"][t]
            ]
            gaps = [("marks", "FX1", D)] if key == "F6.missing" else []
            reject = None
            try:
                verify(d, gaps)
            except (ValueError, KeyError, TypeError) as exc:
                reject = str(exc)
            require(
                bool(reject) == (entry["structural_check"] == "rejected"),
                "validation drift",
            )
            if f in ("P1", "P2", "P3"):
                require(mismatch, "undetected substitution")
            else:
                require(not mismatch, "private inventory drift")
            rel = None
            if not (mismatch or reject):
                Proof("offline", {}).observe(d)
                rel = "h16h" + entry["digest"][:9]
                if rel in data:
                    require(data[rel][-1] == entry["digest"], "collision")
                data[rel] = (f, v, gaps, entry["digest"])
            rows[key] = {
                "release": rel,
                "variant_digest": entry["digest"],
                "control_mismatches": mismatch,
                "rejection": reject,
            }
    require(
        len(rows) == 116 and {k.split(".")[0] for k in rows} == set(cases()),
        "denominator",
    )
    return rows, data


def stage():
    os.umask(0o077)
    os.environ["HC16_HOME"] = str(HOME)
    rows, data = inventory()
    print(
        "selected",
        len(rows),
        "releases",
        len(data),
        "blocked",
        [
            (k, v["control_mismatches"], v["rejection"])
            for k, v in rows.items()
            if not v["release"]
        ],
        flush=True,
    )
    if "--publish" not in sys.argv:
        return
    HOME.mkdir(exist_ok=True, mode=0o700)
    index = HOME / "index.json"
    if index.exists():
        require(index.read_text() == canonical(rows), "index drift")
    else:
        index.write_text(canonical(rows))
    for rel, (f, v, gaps, identity) in data.items():
        stored = root() / "releases" / rel / "inventory.json"

        def producer(*args, f=f, v=v, gaps=gaps, identity=identity):
            d = read(f, v)
            require(digest(d) == identity, "data changed")
            if gaps:
                d["marks"] += [r for r in read(f, "base")["marks"] if r["valued"] == D]
            return convert(d)

        if not stored.exists():
            load(
                rel,
                "retail" if f.startswith("R") else "cases",
                23 if f.startswith("U") else 1,
                0,
                producer,
                {"0": gaps},
            )
        manifest = json.loads(stored.read_text())
        require(
            manifest["parts"]["0"]
            == {k: fingerprint(vs) for k, vs in convert(read(f, v)).items()},
            "issued data mismatch " + rel,
        )
    publish("half", sorted(data))
    print("Published", len(data), Counter(k[0] for k in rows))


if __name__ == "__main__":
    stage()
