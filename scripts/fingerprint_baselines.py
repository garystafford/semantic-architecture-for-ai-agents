"""Read-only, ordered content checksums for bank and phase1 before and after generation."""

from esi.enterprise.store import Snapshot, SOURCE, FIELDS
from bson import BSON
import hashlib, json


def inspect(db):
    counts = db.counts()
    result = {"counts": counts, "sources": {}, "local": {}}
    if counts != json.loads((db.folder / "manifest.json").read_text())["counts"]:
        raise ValueError("Baseline counts differ")
    for f in sorted(db.folder.rglob("*")):
        if f.is_file():
            with f.open("rb") as stream:
                result["local"][str(f.relative_to(db.folder))] = hashlib.file_digest(
                    stream, "sha256"
                ).hexdigest()
    for t, s in SOURCE.items():
        h = hashlib.sha256()
        name = db.prefix + t
        if s == "kyc":
            for row in db.kyc[name].find().sort("_id", 1):
                h.update(BSON.encode(row))
        elif s == "trading":
            order = (
                "cp_id,trade_id,mark_date"
                if t == "marks"
                else ("ccy,rate_date" if t == "fx" else "cp_id")
            )
            with db.trades.raw_stream(
                f"SELECT * FROM {name} ORDER BY {order}", fmt="RowBinary"
            ) as stream:
                for part in stream:
                    h.update(part)
        elif s == "lending":
            with db.sql[s].cursor() as cur:
                cur.execute(f"SELECT * FROM {name} ORDER BY {FIELDS[t][0]}")
                for row in cur:
                    h.update(repr(row).encode())
        else:
            order = "account,seq" if t == "postings" else FIELDS[t][0]
            with (
                db.sql[s].cursor() as c,
                c.copy(
                    f"COPY (SELECT * FROM {name} ORDER BY {order}) TO STDOUT (FORMAT BINARY)"
                ) as stream,
            ):
                for part in stream:
                    h.update(part)
        result["sources"][t] = h.hexdigest()
    return result


def main():
    results = {}
    for name in ("bank", "phase1"):
        with Snapshot(name).open() as db:
            results[name] = inspect(db)
    print(json.dumps(results, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
