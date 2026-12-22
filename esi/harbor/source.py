"""Only the five existing bank readers. No seeding or credentials from the demo."""

import hashlib
import json
import os
from contextlib import ExitStack, contextmanager
from pathlib import Path

from ..enterprise.store import SOURCE, Snapshot
from ..local_auth import local_password

HERE = Path(__file__).parent
BASE = json.loads((HERE / "baseline.json").read_text())
DAY = BASE["as_of"]


def canonical(obj):
    return json.dumps(
        obj, sort_keys=True, separators=(",", ":"), allow_nan=False, default=str
    )


def digest(obj):
    return hashlib.sha256(canonical(obj).encode()).hexdigest()


def sha(path):
    with path.open("rb") as stream:
        h = hashlib.sha256()
        for block in iter(lambda: stream.read(1048576), b""):
            h.update(block)
        return h.hexdigest()


def verify_bank(folder):
    for name, expected in BASE["bank"].items():
        if sha(folder / name) != expected:
            raise ValueError("Unexpected bank version: " + name)


class Bank(Snapshot):
    reader = "study4_"

    def __init__(self, folder):
        super().__init__("bank")
        self.folder = Path(folder)

    def local_secret(self, user):
        return local_password(user)

    @contextmanager
    def open(self):
        import clickhouse_connect
        import psycopg
        import pymysql
        from pymongo import MongoClient

        self.sql = {}
        with ExitStack() as stack:
            for system, internal, external in [
                ("kyc", 27017, 27018),
                ("core", 5432, 5433),
                ("lending", 3306, 3307),
                ("risk", 5432, 5434),
                ("trading", 8123, 8124),
            ]:
                user = self.reader + system
                docker = os.getenv("HARBOR_DOCKER") == "1"
                password = (
                    (Path("/run/secrets") / user).read_text().strip()
                    if docker
                    else self.local_secret(user)
                )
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

    def scan(self, table):
        system = SOURCE[table]
        name = self.prefix + table
        if system == "kyc":
            yield from self.read(table)
        elif system == "trading":
            with self.trades.query_rows_stream("SELECT * FROM " + name) as rows:
                for row in rows:
                    yield dict(zip(rows.source.column_names, row))
        else:
            with self.sql[system].cursor(
                **({"name": "inventory"} if system != "lending" else {})
            ) as cur:
                cur.execute("SELECT * FROM " + name)
                fields = [c[0] for c in cur.description]
                while rows := cur.fetchmany(10000):
                    for row in rows:
                        yield dict(zip(fields, row))
