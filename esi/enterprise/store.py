"""Dedicated, immutable-by-default source snapshots. Only identifiers declared here enter SQL."""

import json
import re
from collections import defaultdict
from contextlib import ExitStack, contextmanager
from pathlib import Path
from random import Random

from ..storage import clickhouse, mongo, relational
from .schema import PARTIES

SYSTEMS = {
    "kyc": ["parties", "ownership"],
    "core": ["customers", "accounts", "postings"],
    "lending": ["borrowers", "lines", "pledges", "sureties"],
    "trading": ["counterparties", "marks", "fx"],
    "risk": ["subjects", "ratings", "ceilings"],
}
SOURCE = {table: system for system, names in SYSTEMS.items() for table in names}
FIELDS = {
    **PARTIES,
    "accounts": [
        "account",
        "cif",
        "loan_ref",
        "ccy",
        "closing_minor",
        "branch",
        "opened",
        "entry_count",
    ],
    "lines": [
        "line_id",
        "borrower_id",
        "servicing_ref",
        "currency",
        "committed_minor",
        "pledge_id",
        "product",
        "maturity",
        "spread_bp",
    ],
    "pledges": ["pledge_id", "ccy", "appraised_minor", "asset_type", "valued_on"],
    "sureties": [
        "guarantee_id",
        "obligor",
        "currency",
        "face_minor",
        "form",
        "expires",
    ],
    "marks": [
        "trade_id",
        "cp_id",
        "mark_date",
        "product",
        "ccy",
        "exposure_minor",
        "book",
    ],
    "ratings": ["review_id", "subject_id", "effective", "grade", "outlook"],
    "ceilings": ["policy_id", "subject_id", "valid_from", "valid_until", "cap_usd"],
    "fx": ["ccy", "rate_date", "usd_per_10000"],
}
LOOKUP = {
    "accounts": "cif",
    "lines": "borrower_id",
    "sureties": "obligor",
    "marks": "cp_id",
    "ratings": "subject_id",
    "ceilings": "subject_id",
}
DATES = {
    "opened",
    "maturity",
    "valued_on",
    "expires",
    "mark_date",
    "effective",
    "valid_from",
    "valid_until",
    "rate_date",
}
NUMBERS = {
    "closing_minor",
    "entry_count",
    "committed_minor",
    "spread_bp",
    "appraised_minor",
    "face_minor",
    "exposure_minor",
    "cap_usd",
    "usd_per_10000",
}


class Snapshot:
    def __init__(self, name="bank"):
        if not re.fullmatch("[a-z][a-z0-9_]{0,19}", name):
            raise ValueError(
                "Snapshot names must use 1-20 lowercase letters, digits or underscores"
            )
        self.name = name
        self.folder = Path("output") / "enterprise" / name
        self.prefix = f"e3_{name}_"

    @contextmanager
    def open(self):
        with ExitStack() as stack:
            self.kyc = stack.enter_context(mongo())["kyc"]
            self.sql = {
                s: stack.enter_context(relational(s))
                for s in ("core", "risk", "lending")
            }
            self.trades = clickhouse()
            stack.callback(self.trades.close)
            yield self

    def create(self):
        # Never truncate or overwrite a previously created snapshot.
        existing = self.kyc.list_collection_names()
        if any(n.startswith(self.prefix) for n in existing) or self.folder.exists():
            raise ValueError("Snapshot already exists. Choose a new --snapshot name.")
        self.folder.mkdir(parents=True)
        for t in SYSTEMS["kyc"]:
            coll = self.kyc.create_collection(self.prefix + t)
            for f in (
                ["legal_name", "registration"]
                if t == "parties"
                else ["holder", "investee"]
            ):
                coll.create_index(f)
        for t, fields in FIELDS.items():
            system = SOURCE[t]
            name = self.prefix + t

            def dtype(f, system=system):
                if f in DATES:
                    return "Date" if system == "trading" else "DATE"
                if f in NUMBERS:
                    return "Int64" if system == "trading" else "BIGINT"
                return "String" if system == "trading" else "VARCHAR(150)"

            spec = ", ".join(f"{f} {dtype(f)}" for f in fields)
            if system == "trading":
                order = "cp_id,trade_id,mark_date" if t == "marks" else fields[0]
                self.trades.command(
                    f"CREATE TABLE {name} ({spec}) ENGINE=MergeTree ORDER BY ({order})"
                )
            else:
                with self.sql[system].cursor() as c:
                    spec = ", ".join(f"{f} {dtype(f)} NOT NULL" for f in fields)
                    c.execute(
                        f"CREATE TABLE {name} ({spec}, PRIMARY KEY ({fields[0]}))"
                    )
                    if t in LOOKUP:
                        c.execute(f"CREATE INDEX {name}_local ON {name} ({LOOKUP[t]})")
                    if t == "accounts":
                        c.execute(f"CREATE INDEX {name}_loan ON {name} (loan_ref)")
        with self.sql["core"].cursor() as c:
            c.execute(f"""CREATE TABLE {self.prefix}postings (
                account VARCHAR(30) NOT NULL, seq INTEGER NOT NULL, posted DATE NOT NULL,
                delta_minor BIGINT NOT NULL, PRIMARY KEY(account,seq))""")
        for db in self.sql.values():
            db.commit()

    def write(self, t, rows):
        if not rows:
            return
        name = self.prefix + t
        system = SOURCE[t]
        if system == "kyc":
            self.kyc[name].insert_many(rows)
            return
        fields = FIELDS[t]
        if system == "trading":
            from datetime import date

            self.trades.insert(
                name,
                [
                    [date.fromisoformat(r[f]) if f in DATES else r[f] for f in fields]
                    for r in rows
                ],
                column_names=list(fields),
            )
            return
        values = [tuple(r[f] for f in fields) for r in rows]
        with self.sql[system].cursor() as c:
            if system == "lending":
                c.executemany(
                    f"INSERT INTO {name} VALUES ({','.join(['%s'] * len(fields))})",
                    values,
                )
            else:
                with c.copy(f"COPY {name} FROM STDIN") as writer:
                    for row in values:
                        writer.write_row(row)

    def read(self, t, field=None, values=None):
        system = SOURCE[t]
        name = self.prefix + t
        if field:
            values = list(set(values))
            if not values:
                return
        if system == "kyc":
            yield from self.kyc[name].find({field: {"$in": values}} if field else {})
            return
        fields = FIELDS[t]
        if field and field not in fields:
            raise ValueError(field)
        query = f"SELECT {','.join(fields)} FROM {name}"
        if system == "trading":
            if field:
                query += f" WHERE {field} IN {{keys:Array(String)}}"
            result = self.trades.query(
                query, parameters={"keys": values} if field else None
            )
            rows = result.result_rows
        else:
            if field:
                query += f" WHERE {field} IN ({','.join(['%s'] * len(values))})"
            with self.sql[system].cursor() as c:
                c.execute(query, values if field else None)
                rows = c.fetchall()
        for row in rows:
            yield {f: str(v) if f in DATES else v for f, v in zip(fields, row)}

    def counts(self):
        out = {}
        for t, system in SOURCE.items():
            name = self.prefix + t
            if system == "kyc":
                n = self.kyc[name].count_documents({})
            elif system == "trading":
                n = self.trades.command(f"SELECT count() FROM {name}")
            else:
                with self.sql[system].cursor() as c:
                    c.execute(f"SELECT count(*) FROM {name}")
                    n = c.fetchone()[0]
            out[t] = int(n)
        return out

    def reconcile_accounts(self):
        with self.sql["core"].cursor() as c:
            c.execute(f"""SELECT count(*) FROM {self.prefix}accounts a FULL JOIN (
                SELECT account, count(*) n, min(seq) lo,max(seq) hi,sum(delta_minor) closing,min(posted) earliest,max(posted) latest
                FROM {self.prefix}postings GROUP BY account) h USING(account)
                WHERE a.account IS NULL OR h.account IS NULL OR a.entry_count<>n OR lo<>1 OR hi<>n
                OR closing<>closing_minor OR earliest<opened OR latest>'2025-12-31'""")
            if c.fetchone()[0]:
                raise ValueError("Account history mismatch")

    def seed(self, groups, seed):
        from .synthetic import group, postings

        if groups < 1:
            raise ValueError("groups must be positive")
        self.create()
        expected = {t: 0 for t in SOURCE}
        with (self.folder / "evaluation.jsonl").open("x") as truth:
            for start in range(0, groups, 500):
                batch = defaultdict(list)
                for g in range(start, min(groups, start + 500)):
                    rows, labels, gold = group(g, seed)
                    print(
                        json.dumps(
                            {"links": labels, "group": gold}, separators=(",", ":")
                        ),
                        file=truth,
                    )
                    for table, items in rows.items():
                        batch[table].extend(items)
                for table, items in batch.items():
                    Random(f"{seed}/{start}/{table}").shuffle(items)
                    self.write(table, items)
                    expected[table] += len(items)
                with (
                    self.sql["core"].cursor() as c,
                    c.copy(f"COPY {self.prefix}postings FROM STDIN") as writer,
                ):
                    for account in batch["accounts"]:
                        for row in postings(account, seed):
                            writer.write_row(row)
                        expected["postings"] += account["entry_count"]
                for db in self.sql.values():
                    db.commit()
                if start % 2500 == 0:
                    print(f"Loaded {min(groups, start + 500)} groups", flush=True)
        if self.counts() != expected:
            raise ValueError("Unexpected source counts")
        self.reconcile_accounts()
        manifest = {
            "snapshot": self.name,
            "seed": seed,
            "groups": groups,
            "counts": expected,
            "records": sum(expected.values()),
        }
        (self.folder / "manifest.json").write_text(
            json.dumps(manifest, indent=2) + "\n"
        )
        return manifest
