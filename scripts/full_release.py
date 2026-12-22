"""Create the dedicated full-sized synthetic snapshot. Never append to an existing book."""

import os
from collections import defaultdict
from pathlib import Path
from random import Random
from resource import RUSAGE_SELF, getrusage
from time import monotonic

from esi.enterprise.resolve import resolve
from esi.enterprise.store import Snapshot
from esi.enterprise.synthetic import group, postings
from esi.harbor.book_source import EXTENSIONS, KYC, REGISTER, TABLES, ensure
from esi.harbor.full_source import FULL, READER, FullSource, fingerprint, hashed
from esi.harbor.source import DAY, canonical, sha
from scripts.portfolio_sources import STAMP, grant
from scripts.provision_native import HOME, admin, password

ROOT = Path("output/phase7")
BOOK = ROOT / FULL
SEED = 1407
GROUPS = 25000


class Reader(FullSource):
    def local_secret(self, user):
        ensure((HOME / (user + ".secret")).is_file(), "Missing reader")
        return password(user)


def create(db):
    ensure(
        HOME.stat().st_mode & 0o077 == 0 and (HOME / "mongo_admin.secret").is_file(),
        "Private admin config required",
    )
    for s in set(TABLES.values()):
        ensure(not (HOME / (READER + s + ".secret")).exists(), "Reader collision")
    with admin() as client:
        ensure(
            not client.kyc.command("usersInfo", READER + "kyc")["users"],
            "Reader exists",
        )
    db.create()
    for t in KYC[2:]:
        db.kyc.create_collection(db.prefix + t)
    for t, (s, fields) in EXTENSIONS.items():
        if s == "trading":
            db.trades.command(
                f"CREATE TABLE {db.prefix + t} ({','.join(f + ' String' for f in fields)}) ENGINE=MergeTree ORDER BY instrument_key"
            )
        else:
            with db.sql[s].cursor() as cur:
                cur.execute(
                    f"CREATE TABLE {db.prefix + t} ({','.join(f + ' VARCHAR(150) NOT NULL' for f in fields)},PRIMARY KEY ({fields[0]}))"
                )
    for conn in db.sql.values():
        conn.commit()


def write(db, t, rows):
    if t in KYC[2:]:
        db.kyc[db.prefix + t].insert_many(rows)
    elif t in EXTENSIONS:
        s, fields = EXTENSIONS[t]
        vals = [tuple(r[f] for f in fields) for r in rows]
        if s == "trading":
            db.trades.insert(db.prefix + t, vals, column_names=list(fields))
        else:
            with db.sql[s].cursor() as cur:
                if s == "lending":
                    cur.executemany(
                        f"INSERT INTO {db.prefix + t} VALUES ({','.join(['%s'] * len(fields))})",
                        vals,
                    )
                else:
                    with cur.copy(f"COPY {db.prefix + t} FROM STDIN") as writer:
                        for v in vals:
                            writer.write_row(v)
    else:
        db.write(t, rows)


def batch(start, count, issuing):
    out = defaultdict(list)

    def issue(t, ident, local, ccy, bridge, opened, end):
        out[t].append(
            dict(
                zip(
                    REGISTER,
                    [ident, local, ccy, opened, end, "", "active", FULL, bridge],
                    strict=True,
                )
            )
        )

    for i in range(start, start + count):
        rows, _, _ = group(i, SEED, issue=issue if issuing else None)
        if issuing:
            continue
        for t, values in rows.items():
            out[t].extend(values)
        incoming = defaultdict(list)
        for edge in rows["ownership"]:
            incoming[edge["investee"]].append(edge)
        for p in rows["parties"]:
            k = p["_id"]
            evidence = {
                "party": k,
                "valid_from": p["incorporated"],
                "valid_until": "",
                "recorded_at": STAMP,
                "supersedes": "",
                "approved": True,
            }
            out["registrations"].append(
                dict(_id="J" + k, code=p["jurisdiction"], evidence="R" + k, **evidence)
            )
            code, desc = Random(f"filing/{SEED}/{k}").choice(
                [
                    ("28", "Machine tools"),
                    ("26", "Industrial electronics"),
                    ("46", "Machinery distribution"),
                    ("62", "Software services"),
                    ("64", "Holding company"),
                ]
            )
            out["activities"].append(
                dict(
                    _id="V" + k,
                    scheme="ISIC-5",
                    code=code,
                    description=desc,
                    designation="primary",
                    evidence="F" + k,
                    **evidence,
                )
            )
            listed = incoming[k]
            control = any(
                e["right"] == "control"
                and e["valid_from"] <= DAY <= (e["valid_until"] or "9999-12-31")
                for e in listed
            )
            out["disclosures"].append(
                {
                    "_id": "D" + k,
                    "party": k,
                    "as_of": DAY,
                    "recorded_at": STAMP,
                    "evidence": "A" + k,
                    "source": "KYC attestation",
                    "status": "complete" if control else "none",
                    "edges": sorted(e["_id"] for e in listed),
                }
            )
        for r in rows["ratings"]:
            out["review_events"].append(
                {
                    "review_id": r["review_id"],
                    "scale_id": "HC-6-v1",
                    "recorded_at": r["effective"] + "T12:00:00Z",
                    "status": "active",
                    "supersedes": "",
                }
            )
    return out


def load(db):
    meta = {
        "snapshot": FULL,
        "groups": GROUPS,
        "seed": SEED,
        "as_of": DAY,
        "tables": {},
        "postings": 0,
    }
    for issuing in [True, False]:
        hashes = defaultdict(list)
        for start in range(0, GROUPS, 500):
            data = batch(start, 500, issuing)
            for t, rows in data.items():
                if not rows:
                    continue
                Random(f"{SEED}/{start}/{t}").shuffle(rows)
                hashes[t].extend(map(hashed, rows))
                write(db, t, rows)
            if not issuing:
                with (
                    db.sql["core"].cursor() as c,
                    c.copy(f"COPY {db.prefix}postings FROM STDIN") as writer,
                ):
                    for a in data["accounts"]:
                        for row in postings(a, SEED):
                            writer.write_row(row)
                        meta["postings"] += a["entry_count"]
            for conn in db.sql.values():
                conn.commit()
            if (start + 500) % 2500 == 0:
                print("issued" if issuing else "loaded", start + 500)
        meta["tables"].update({t: fingerprint(values) for t, values in hashes.items()})
        del hashes
        if issuing:
            with (BOOK / "issued.json").open("x") as f:
                f.write(canonical(meta))
            meta["issued"] = sha(BOOK / "issued.json")
    ensure(set(meta["tables"]) == set(TABLES), "Incomplete load")
    ensure(
        all(
            n == (meta["postings"] if t == "postings" else meta["tables"][t]["count"])
            for t, n in db.counts().items()
        ),
        "Count mismatch",
    )
    db.reconcile_accounts()
    for s in sorted(set(TABLES.values())):
        grant(db, s, READER)
    with (BOOK / "manifest.json").open("x") as f:
        f.write(canonical(meta))


def main():
    os.umask(0o077)
    start = monotonic()
    if not BOOK.exists():
        with Snapshot(FULL).open() as db:
            db.folder = BOOK
            create(db)
            load(db)
    with Reader(BOOK).open() as reader:
        ensure(reader.meta["issued"] == sha(BOOK / "issued.json"), "Issuance drift")
        audit = {}
        for t in TABLES:
            print("verified", t, sum(1 for _ in reader.rows(t, audit)))
        if not (BOOK / "resolution.sqlite").exists():
            audit["decisions"] = resolve(reader)
        audit.update(
            elapsed_seconds=monotonic() - start,
            peak_rss_bytes=getrusage(RUSAGE_SELF).ru_maxrss,
            index=sha(BOOK / "resolution.sqlite"),
            manifest=sha(BOOK / "manifest.json"),
        )
        with (ROOT / f"verified-{os.getpid()}.json").open("x") as f:
            f.write(canonical(audit))
        print(
            "verified release",
            audit["manifest"],
            audit["index"],
            audit["elapsed_seconds"],
        )


if __name__ == "__main__":
    main()
