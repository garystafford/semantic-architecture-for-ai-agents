"""Reproduce ER8 with unchanged rules on a separate bank-sized replication."""

import json
from pathlib import Path

from .__main__ import digest, dump
from .continuation import hashes, parity, run
from .inputs import Fresh

STUDY = Path("output/er-study")
V1 = STUDY / "v1"
V2 = STUDY / "v2"
SEED = 902109
N = 25000


def read(p):
    return json.loads(p.read_text())


def verify():
    parity(read(V2 / "run.json")["prior"], hashes(V1))
    parity(read(V2 / "complete.json")["comparison"], digest(V2 / "comparison.csv"))
    for f, h in read(V2 / "run.json")["source"].items():
        parity(h, digest(Path(__file__).resolve().parents[1] / f))
    return hashes(V2)


def build(folder):
    before = verify()
    folder.mkdir(parents=True)
    dump(folder / "prior.json", before)
    db = Fresh(folder, SEED, N)
    db.name = "validation"
    results = run(db, folder, None, read(V1 / "model.json"), read(V2 / "weights.json"))
    parity(before, verify())
    if not all(r["safe"] for arm in results.values() for r in arm):
        raise ValueError("Validation baseline errors. Inspect before continuing.")
    dump(
        folder / "complete.json",
        {"baseline": digest(folder / "summary.json"), "seed": SEED, "groups": N},
    )


if __name__ == "__main__":
    import argparse

    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("destination", type=Path)
    build(p.parse_args().destination)
