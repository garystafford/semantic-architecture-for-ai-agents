"""Offline, read-only scan. Preserves both manifests on any mismatch."""

from scripts.fingerprint_baselines import inspect
from esi.enterprise.store import Snapshot
from bson import BSON
import hashlib, json, sys, os
from .contract import OUT, Halt
from .schema import EXT, physical, FIELDS_ALL
from .sources import verify_bank


def baseline():
    results = {}
    for name in ("bank", "phase1", "phase11"):
        with Snapshot(name).open() as db:
            results[name] = inspect(db)
            if name == "phase11":
                h = hashlib.sha256()
                for row in db.kyc.e3_phase11_identity_history.find().sort("_id", 1):
                    h.update(BSON.encode(row))
                results[name]["sources"]["identity_history"] = h.hexdigest()
    return results


def extension(db):
    info = {}
    for t, (s, _) in EXT.items():
        name = physical(t)
        key = FIELDS_ALL[t][0]
        h = hashlib.sha256()
        if s == "kyc":
            for row in db.kyc[name].find().sort("_id", 1):
                h.update(BSON.encode(row))
        elif s == "trading":
            with db.trades.raw_stream(
                f"SELECT * FROM {name} ORDER BY {key}", fmt="RowBinary"
            ) as stream:
                for chunk in stream:
                    h.update(chunk)
        else:
            with db.sql[s].cursor() as cur:
                cur.execute(f"SELECT * FROM {name} ORDER BY {key}")
                for row in cur:
                    h.update(repr(row).encode())
        info[t] = h.hexdigest()
    return info


def check(path):
    verify_bank()
    with (OUT / path).open("x") as f:
        result = baseline()
        json.dump(result, f, sort_keys=True)
    if result != json.loads((OUT / "before.json").read_text()):
        raise Halt("baseline drift")
    with Snapshot("phase11").open() as db:
        hashes = extension(db)
    reference = OUT / "extension-digests.json"
    if reference.exists():
        if json.loads(reference.read_text()) != hashes:
            raise Halt("extension drift")
    else:
        with reference.open("x") as f:
            json.dump(hashes, f, sort_keys=True)
    print("Three baselines identical. All extension tables fingerprinted.")


if __name__ == "__main__":
    os.umask(0o077)
    check("after.json")
