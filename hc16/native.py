"""Read immutable source partitions with independent content checks on exhaustion."""

import hashlib
import json
import os
import re
from contextlib import ExitStack, contextmanager
from pathlib import Path

from esi.harbor.source import Bank

from . import credit_catalog as credit
from .contract import FIELDS, SOURCE, canonical, require


def check_name(name):
    require(bool(re.fullmatch(r"h16[a-z0-9]{1,11}", name)), "release name")
    return name


def fingerprint(rows):
    # Ordered by row digest, independent of arrival order. Includes duplicates.
    hashes = sorted(hashlib.sha256(canonical(row).encode()).digest() for row in rows)
    return [len(hashes), hashlib.sha256(b"".join(hashes)).hexdigest()]


def verify_inventory(table, received, issued):
    require(received == issued, "source inventory mismatch " + table)


def root():
    return Path(os.environ.get("HC16_HOME", "output/v16"))


def partition(name):
    return root() / "releases" / check_name(name)


def secrets():
    return root() / "secrets"


class Reader(Bank):
    def __init__(self, name):
        self.name = check_name(name)
        self.reader = name + "_"
        self.prefix = "e3_" + name + "_"
        self.folder = partition(name)
        self.audit = []
        inventory = (
            Path("/release") / (name + ".json")
            if os.getenv("HARBOR_DOCKER") == "1"
            else self.folder / "inventory.json"
        )
        self.manifest = json.loads(inventory.read_text())

    def local_secret(self, user):
        return (secrets() / user).read_text().strip()

    @contextmanager
    def open(self, systems=None):
        import clickhouse_connect
        import psycopg
        import pymysql
        from pymongo import MongoClient

        docker = os.getenv("HARBOR_DOCKER") == "1"
        if docker:
            readers = json.loads(Path("/run/secrets/readers.json").read_text())
        self.sql = {}
        with ExitStack() as stack:
            for system, internal, external in [
                ("kyc", 27017, 27018),
                ("core", 5432, 5433),
                ("lending", 3306, 3307),
                ("risk", 5432, 5434),
                ("trading", 8123, 8124),
            ]:
                if systems is not None and system not in systems:
                    continue
                user = self.reader + system
                password = readers[user] if docker else self.local_secret(user)
                params = {
                    "host": system if docker else "127.0.0.1",
                    "port": internal if docker else external,
                    "password": password,
                }
                if system == "kyc":
                    self.kyc = stack.enter_context(
                        MongoClient(
                            **params,
                            username=user,
                            authSource=system,
                            retryWrites=False,
                            serverSelectionTimeoutMS=5000,
                        )
                    )[system]
                elif system == "lending":
                    self.sql[system] = stack.enter_context(
                        pymysql.connect(
                            **params,
                            user=user,
                            database=system,
                            init_command="SET SESSION TRANSACTION READ ONLY",
                            read_timeout=31,
                        )
                    )
                elif system == "trading":
                    self.trades = clickhouse_connect.get_client(
                        **params, username=user, database=system, query_retries=0
                    )
                    stack.callback(self.trades.close)
                else:
                    self.sql[system] = stack.enter_context(
                        psycopg.connect(
                            **params,
                            user=user,
                            dbname=system,
                            options="-c default_transaction_read_only=on -c search_path=pg_catalog,public",
                        )
                    )
            yield self

    def rows(self, t, part, verify=True):
        sources, fields_by_name = SOURCE, FIELDS
        if self.manifest.get("credit") == credit.INVENTORY:
            sources, fields_by_name = SOURCE | credit.SOURCE, FIELDS | credit.FIELDS
        require(
            t in sources and str(part) in self.manifest["parts"], "unknown partition"
        )
        source = sources[t]
        name = self.prefix + t
        fields = fields_by_name[t]
        query = f"SELECT {','.join(quote(f, source) for f in fields)} FROM {name} WHERE packet={int(part)}"
        if source == "kyc":
            query = "find " + name + " packet=" + str(part)
            records = [
                tuple(d[f] for f in fields)
                for d in self.kyc[name].find({"packet": part}, {"_id": 0})
            ]
        elif source == "trading":
            records = list(self.trades.query(query).result_rows)
        else:
            with self.sql[source].cursor() as cur:
                cur.execute(query)
                records = list(cur.fetchall())
        proof = fingerprint(records)
        self.audit.append([source, t, part, proof, query])
        if verify:
            verify_inventory(t, proof, self.manifest["parts"][str(part)][t])
        return records

    def covers(self):
        parts = sorted(map(int, self.manifest["parts"]))
        require(parts and parts[0] == 0, "missing root packet")
        return {0: parts} if self.manifest.get("credit") else {i: [i] for i in parts}

    def read_cover(self, part, tables):
        # A physical partition is a verified I/O unit, never a credit perimeter.
        names = sorted(set(tables))
        data = {k: [] for k in names}
        for packet in self.covers()[part]:
            for k, rows in self.read_part(packet, names).items():
                data[k].extend(rows)
        return data

    def read_part(self, part, tables):
        columns = FIELDS | credit.FIELDS
        return {
            t: [dict(zip(columns[t], r, strict=True)) for r in self.rows(t, part)]
            for t in sorted(set(tables))
        }


def quote(f, s):
    c = '"' if s in ("core", "risk") else chr(96)
    return c + f + c
