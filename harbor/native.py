"""Read native partitions and reconcile each delivery against its source instructions."""

import hashlib
import json
import os
import re
from contextlib import ExitStack, contextmanager
from pathlib import Path

from . import credit_catalog as credit
from . import telemetry
from .contract import FIELDS, SOURCE, canonical, require


def check_name(name):
    require(bool(re.fullmatch(r"[a-z][a-z0-9_]{0,19}", name)), "release name")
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


class Reader:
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
    def open(self, systems=None, role="reader"):
        require(role in {"reader", "notice", "owner"}, "invalid access")
        owner = role == "owner"
        import clickhouse_connect
        import psycopg
        import pymysql
        from pymongo import MongoClient

        docker = os.getenv("HARBOR_DOCKER") == "1"
        simulator = os.getenv("HARBOR_SIMULATOR") == "1"
        networked = docker or os.getenv("HARBOR_SOURCE_DOCKER") == "1"
        if docker:
            require(not owner, "operator unavailable in service")
        if docker or (simulator and not owner):
            readers = json.loads(
                Path(
                    "/run/secrets/"
                    + ("notices.json" if role == "notice" else "readers.json")
                ).read_text()
            )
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
                user = (
                    {"owner": "w_", "notice": "n_", "reader": ""}[role]
                    + self.reader
                    + system
                )
                if owner:
                    writers = Path(os.getenv("HARBOR_WRITER_DIR", root() / "operator"))
                    password = (writers / (user + ".secret")).read_text().strip()
                elif docker or simulator:
                    password = readers[user]
                else:
                    password = self.local_secret(user)
                params = {
                    "host": system if networked else "127.0.0.1",
                    "port": (
                        internal
                        if networked
                        else int(
                            os.getenv(
                                "ESI_"
                                + {
                                    "kyc": "MONGO",
                                    "trading": "CLICKHOUSE",
                                    "lending": "MYSQL",
                                }.get(system, system.upper())
                                + "_PORT",
                                external,
                            )
                        )
                    ),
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
                            init_command=(
                                None if owner else "SET SESSION TRANSACTION READ ONLY"
                            ),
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
                            options=(
                                ""
                                if owner
                                else "-c default_transaction_read_only=on -c search_path=pg_catalog,public"
                            ),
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
        with telemetry.read("native", source):
            return self._rows(t, part, verify, source, fields_by_name[t])

    def _rows(self, t, part, verify, source, fields):
        name = self.prefix + t
        query = f"SELECT {','.join(quote(f, source) for f in fields)} FROM {name} WHERE packet={int(part)}"
        params = ()
        if source == "core" and self.manifest.get("operational"):
            from .operational import selection

            snap = selection.get()
            if (
                snap
                and snap["scope"]
                and t
                in (
                    "accounts",
                    "account_register",
                    "branches",
                    "postings",
                    "statements",
                )
            ):
                key = "instrument" if t == "account_register" else "account"
                query += " AND " + key + " = ANY(%s)"
                params = (snap["scope"],)
        if source == "kyc":
            query = "find " + name + " packet=" + str(part)
            records = [
                tuple(d[f] for f in fields)
                for d in self.kyc[name].find({"packet": part}, {"_id": 0})
            ]
        elif source == "trading":
            with self.trades.query_row_block_stream(query) as stream:
                records = [row for block in stream for row in block]
        else:
            connection = self.sql[source]
            if self.manifest.get("operational") and source in ("core", "risk"):
                cursor = connection.cursor(name="harbor_records")
            elif self.manifest.get("operational") and source == "lending":
                from pymysql.cursors import SSCursor

                cursor = connection.cursor(SSCursor)
            else:
                cursor = connection.cursor()
            with cursor as cur:
                cur.execute(query, params) if params else cur.execute(query)
                records = []
                while batch := cur.fetchmany(1024):
                    records.extend(batch)
        if self.manifest.get("operational"):
            from .operational import apply_rows

            records = apply_rows(self, source, t, part, fields, records)
            self.audit.append([source, t, part, len(records), query])
            return records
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
