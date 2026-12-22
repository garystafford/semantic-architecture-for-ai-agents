"""Offline extraction. Keep keyed fingerprints and approved KYC fields only."""

import argparse
import os
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from ..enterprise.resolve import open_index
from ..enterprise.store import FIELDS, LOOKUP, SOURCE
from .contracts import KEYS
from .source import BASE, DAY, Bank, canonical, digest, sha, verify_bank

DIRECTORIES = {
    "accounts": "customers",
    "lines": "borrowers",
    "sureties": "borrowers",
    "marks": "counterparties",
    "ceilings": "subjects",
    "ratings": "subjects",
}
PARTY_FIELDS = [
    "_id",
    "legal_name",
    "jurisdiction",
    "registration",
    "aliases",
    "is_parent",
    "industry",
]
EDGE_FIELDS = [
    "_id",
    "holder",
    "investee",
    "right",
    "stake_bp",
    "valid_from",
    "valid_until",
]


def projected(table, row):
    if table == "parties":
        return {k: row[k] for k in PARTY_FIELDS}
    if table == "ownership":
        if set(row) != set(EDGE_FIELDS):
            raise ValueError("Unexpected relationship schema")
        return row
    if set(row) != set(FIELDS[table]):
        raise ValueError("Unexpected schema: " + table)
    return row


def keys(table, row):
    values = [row[k] for k in KEYS[table]]
    return values[0] if len(values) == 1 else canonical(values)


def extract(db, target):
    verify_bank(db.folder)
    target.mkdir(parents=True, exist_ok=False)
    path = target / "inventory.sqlite"
    with closing(sqlite3.connect(path)) as inv, closing(open_index(db)) as index:
        inv.executescript("""
          CREATE TABLE records(t TEXT,k TEXT,owner TEXT,bridge TEXT,h TEXT,kyc TEXT,PRIMARY KEY(t,k)) WITHOUT ROWID;
          CREATE TABLE links(d TEXT,id TEXT,status TEXT,party TEXT,reason TEXT,bounded INTEGER,PRIMARY KEY(d,id)) WITHOUT ROWID;
          CREATE TABLE usage(d TEXT,id TEXT,t TEXT,PRIMARY KEY(d,id,t)) WITHOUT ROWID;
        """)
        inv.executemany(
            "INSERT INTO links VALUES(?,?,?,?,?,?)",
            index.execute("""
           SELECT directory,local_id,status,kyc,reason,status='matched' FROM decisions
        """),
        )
        inv.executemany(
            "UPDATE links SET bounded=1 WHERE d=? AND id=? AND status='review'",
            index.execute("SELECT DISTINCT directory,local_id FROM concerns"),
        )
        start = datetime.now(timezone.utc).isoformat()
        for t in SOURCE:
            total = count = 0
            for raw in db.scan(t):
                h = digest(raw)
                total += int(h, 16)
                count += 1
                if t == "postings":
                    continue
                row = projected(t, raw)
                k = keys(t, row)
                if not k:
                    raise ValueError("Missing key")
                owner = row[LOOKUP[t]] if t in LOOKUP else row.get("holder", k)
                if t in DIRECTORIES:
                    inv.execute(
                        "INSERT OR IGNORE INTO usage VALUES(?,?,?)",
                        (DIRECTORIES[t], owner, t),
                    )
                master = t in ("parties", "ownership")
                inv.execute(
                    "INSERT INTO records VALUES(?,?,?,?,?,?)",
                    (
                        t,
                        k,
                        owner,
                        row.get("loan_ref", row.get("servicing_ref")),
                        digest(row) if master else h,
                        canonical(row) if master else None,
                    ),
                )
            if [count, hex(total)] != BASE["tables"][t]:
                raise ValueError("Source content drift: " + t)
            inv.commit()
            print(t, count, "verified", flush=True)
        inv.executescript("""
           CREATE INDEX by_owner ON records(t,owner);
           CREATE INDEX by_bridge ON records(t,bridge);
           CREATE UNIQUE INDEX facility ON records(bridge) WHERE t='lines';
           CREATE INDEX by_party ON links(party);
        """)
        directories = "('customers','borrowers','counterparties','subjects')"
        for query in [
            f"SELECT t,k FROM records WHERE t IN {directories} EXCEPT SELECT d,id FROM links",
            f"SELECT d,id FROM links EXCEPT SELECT t,k FROM records WHERE t IN {directories}",
            "SELECT d,id FROM usage EXCEPT SELECT d,id FROM links",
            "SELECT party FROM links WHERE status='matched' EXCEPT SELECT k FROM records WHERE t='parties'",
            "SELECT id FROM links WHERE (status='matched') != (party IS NOT NULL)",
            "SELECT bridge FROM records WHERE t='accounts' EXCEPT SELECT bridge FROM records WHERE t='lines'",
            "SELECT bridge FROM records WHERE t='lines' EXCEPT SELECT bridge FROM records WHERE t='accounts'",
        ]:
            if inv.execute(query).fetchone():
                raise ValueError("Unreconciled source keys: " + query)
        unknown = dict(
            inv.execute("""SELECT t,count(*) FROM usage JOIN links USING(d,id)
            WHERE bounded=0 GROUP BY t""")
        )
        statuses = dict(
            inv.execute("SELECT status,count(*) FROM links GROUP BY status")
        )
    verify_bank(db.folder)
    meta = {
        "as_of": DAY,
        "started": start,
        "completed": datetime.now(timezone.utc).isoformat(),
        "sources": BASE,
        "unbounded": unknown,
        "identities": statuses,
        "inventory": sha(path),
    }
    (target / "extract.json").write_text(canonical(meta))
    print(statuses, "unbounded product references", unknown)


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument("bank", type=Path)
    parser.add_argument("target", type=Path)
    args = parser.parse_args()
    with Bank(args.bank).open() as bank:
        extract(bank, args.target)
