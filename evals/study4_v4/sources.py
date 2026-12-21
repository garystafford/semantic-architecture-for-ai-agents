"""Only local native connectors. Fail closed unless the source state is attested."""

import json
import os
import re
import sqlite3
from contextlib import ExitStack, closing

from esi.local_auth import local_password

from .contract import (
    BANK,
    DAY,
    PREFIX,
    SOURCE,
    SOURCES,
    SYSTEMS,
    Denied,
    Halt,
    Invalid,
    digest,
    filehash,
)
from .queries import compile_read

EXPECTED = {
    "manifest.json": "0f838937c29a947841bf34f47ae13c7cd00566224733e9b5407f7657d22380f6",
    "resolution.sqlite": "da3b6f4726086c6a5140923f256820c05ce52f3b3c50c4eb21178546774eb734",
}


def verify_bank():
    if any(filehash(BANK / name) != h for name, h in EXPECTED.items()):
        raise Halt("source manifest or identity index drift")
    return json.loads((BANK / "manifest.json").read_text())


def identity(role, ids, records):
    if not role.identity or not ids or any("parties:" + k not in records for k in ids):
        raise Denied()
    directories = sorted(
        t
        for t in ("customers", "subjects", "counterparties", "borrowers")
        if SOURCE[t] in role.sources
    )
    slots = ",".join("?" for _ in directories)
    out = []
    with closing(
        sqlite3.connect((BANK / "resolution.sqlite").as_uri() + "?mode=ro", uri=True)
    ) as db:
        for k in sorted(set(ids)):
            for directory, local, status, reason in db.execute(
                f"""SELECT directory,local_id,status,reason FROM decisions WHERE kyc=? AND directory IN ({slots})
                UNION ALL SELECT directory,local_id,d.status,d.reason FROM concerns c JOIN decisions d USING(directory,local_id) WHERE c.kyc=? AND c.directory IN ({slots}) ORDER BY 1,2""",
                (k, *directories, k, *directories),
            ):
                if SOURCE[directory] in role.sources:
                    out.append(
                        {
                            "kyc": k,
                            "directory": directory,
                            "local_id": local,
                            "status": status,
                            "reason": reason,
                        }
                    )
    return out


def credential(s):
    password = os.getenv("ESI_STUDY4_" + s.upper())
    if not password:
        try:
            password = local_password("study4_" + s)
        except (OSError, ValueError) as exc:
            raise Halt("missing independent study credential for " + s) from exc
    return "study4_" + s, password


def mongo_enforced():
    # An authenticated session alone cannot prove that MongoDB enforces roles.
    from pymongo import MongoClient
    from pymongo.errors import OperationFailure

    with MongoClient(
        "127.0.0.1", 27018, serverSelectionTimeoutMS=5000, retryReads=False
    ) as anon:
        try:
            anon.kyc.command("listCollections", nameOnly=True)
        except OperationFailure as exc:
            if exc.code == 13:
                return
            raise Halt("unable to check MongoDB authorization") from exc
    raise Halt("anonymous MongoDB collection listing permitted")


def rows(cursor):
    cols = [c[0] for c in cursor.description]
    if len(cols) != len(set(cols)):
        raise Invalid("alias duplicate columns")
    for row in cursor:
        yield dict(zip(cols, row))


class Native:
    """Each instance belongs to one conversation or one setup audit."""

    def __init__(self):
        self.stack = ExitStack()
        self.clients = {}
        self.versions = {}

    def __exit__(self, *args):
        self.stack.close()

    def __enter__(self):
        try:
            mongo_enforced()
            creds = {s: credential(s) for s in sorted(SOURCES)}
            if len({p for u, p in creds.values()}) != 5:
                raise Halt("shared source secret")
            for s, (user, password) in creds.items():
                self.connect(s, user, password)
            if self.clients.keys() != SOURCES:
                raise Halt("missing source")
            return self
        except BaseException:
            self.stack.close()
            raise

    def connect(self, s, user, password):
        host = "127.0.0.1"
        if s == "kyc":
            from pymongo import MongoClient

            c = self.stack.enter_context(
                MongoClient(
                    host,
                    27018,
                    username=user,
                    password=password,
                    authSource="kyc",
                    retryReads=False,
                    retryWrites=False,
                    serverSelectionTimeoutMS=5000,
                )
            )
            priv = c.admin.command("connectionStatus", showPrivileges=True)["authInfo"][
                "authenticatedUserPrivileges"
            ]
            if {v["resource"].get("collection") for v in priv} != {
                PREFIX + t for t in SYSTEMS[s]
            } or any(
                set(v["actions"]) != {"find"}
                or v["resource"].get("db") != "kyc"
                or v["resource"].get("collection")
                not in {PREFIX + t for t in SYSTEMS[s]}
                for v in priv
            ):
                raise Halt("unexpected KYC grants")
            self.versions[s] = [
                c.server_info()["version"],
                sorted(priv, key=lambda p: p["resource"]["collection"]),
            ]
        elif s == "lending":
            import pymysql

            c = self.stack.enter_context(
                pymysql.connect(
                    host=host,
                    port=3307,
                    user=user,
                    password=password,
                    database=s,
                    autocommit=True,
                    local_infile=False,
                    read_timeout=31,
                )
            )
            with c.cursor() as cur:
                cur.execute("SET SESSION TRANSACTION READ ONLY")
                cur.execute("SET SESSION max_execution_time=30000")
                cur.execute("SELECT VERSION(),@@transaction_read_only")
                ver, ro = cur.fetchone()
                cur.execute("SHOW GRANTS")
                grants = sorted(x[0] for x in cur)
                check_grants(s, grants)
                if not ro:
                    raise Halt("not read only")
                self.versions[s] = [ver, grants]
        elif s == "trading":
            import clickhouse_connect

            c = clickhouse_connect.get_client(
                host=host,
                port=8124,
                database=s,
                username=user,
                password=password,
                query_retries=0,
            )
            self.stack.callback(c.close)
            grants = sorted(x[0] for x in c.query("SHOW GRANTS").result_rows)
            check_grants(s, grants)
            if (
                int(c.command("SELECT getSetting('readonly')")) != 1
                or float(c.command("SELECT getSetting('max_execution_time')")) != 30
            ):
                raise Halt("not read only")
            self.versions[s] = [c.server_version, grants]
        else:
            import psycopg

            c = self.stack.enter_context(
                psycopg.connect(
                    host=host,
                    port={"core": 5433, "risk": 5434}[s],
                    user=user,
                    password=password,
                    dbname=s,
                    autocommit=True,
                    options="-c default_transaction_read_only=on -c statement_timeout=30000 -c search_path=pg_catalog,public",
                )
            )
            ver, ro, admin = c.execute(
                "SELECT version(),current_setting('transaction_read_only'),rolsuper OR rolcreaterole OR rolcreatedb OR rolreplication OR rolbypassrls FROM pg_roles WHERE rolname=current_user"
            ).fetchone()
            grants = c.execute(
                "SELECT table_name,privilege_type FROM information_schema.role_table_grants WHERE grantee=current_user ORDER BY 1,2"
            ).fetchall()
            if (
                admin
                or ro != "on"
                or set(grants) != {(PREFIX + t, "SELECT") for t in SYSTEMS[s]}
            ):
                raise Halt("unexpected PostgreSQL grants")
            effective = c.execute(
                """SELECT n.nspname,c.relname,
              has_table_privilege(c.oid,'INSERT,UPDATE,DELETE,TRUNCATE,TRIGGER,REFERENCES')
              FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
              WHERE n.nspname NOT IN ('pg_catalog','information_schema') AND c.relkind IN ('r','v','m','f','p')
              AND has_table_privilege(c.oid,'SELECT,INSERT,UPDATE,DELETE,TRUNCATE,TRIGGER,REFERENCES')"""
            ).fetchall()
            if set(effective) != {("public", PREFIX + t, False) for t in SYSTEMS[s]}:
                raise Halt("unexpected effective PG rights")
            self.versions[s] = [ver, list(map(list, grants))]
        self.clients[s] = c

    def read(self, plan):
        try:
            yield from self._read(plan)
        except Exception as exc:
            # Known statement errors can be corrected. Connection/auth faults always suspend.
            code = getattr(exc, "sqlstate", None) or getattr(exc, "code", None)
            if (
                (plan.source == "lending" or not code)
                and exc.args
                and type(exc.args[0]) is int
            ):
                code = exc.args[0]
            if plan.source == "trading" and not code:
                match = re.match(
                    r"Received ClickHouse exception, code: (\d+)\b", str(exc)
                )
                if match:
                    code = int(match.group(1))
            known = {
                "core": {
                    "42703",
                    "42601",
                    "42803",
                    "42883",
                    "42804",
                    "22012",
                    "22007",
                    "22P02",
                    "57014",
                },
                "lending": {1054, 1064, 1055, 1111, 1292, 3024},
                "kyc": {2, 9, 50, 15999, 168, 28651},
                "trading": {43, 46, 47, 53, 60, 62, 159, 184, 215, 386},
            }
            known["risk"] = known["core"]
            if code in known[plan.source]:
                raise Invalid(
                    f"Native query failed ({code}). Check fields, grouping, types or query time."
                ) from exc
            if isinstance(exc, (Halt, Invalid)):
                raise
            raise Halt("native connector fault " + plan.source) from exc

    def _read(self, plan):
        s = plan.source
        c = self.clients[s]
        q = plan.statement
        if s == "kyc":
            coll = c.kyc[q["collection"]]
            if "pipeline" in q:
                cursor = coll.aggregate(q["pipeline"], maxTimeMS=30000)
            else:
                cursor = coll.find(
                    q.get("filter", {}),
                    q.get("projection"),
                    skip=q.get("skip", 0),
                    limit=q.get("limit", 0),
                ).max_time_ms(30000)
                if q.get("sort"):
                    cursor = cursor.sort([tuple(x) for x in q["sort"]])
            with cursor:
                yield from cursor
        elif s == "trading":
            with c.query_rows_stream(q) as stream:
                cols = stream.source.column_names
                if len(set(cols)) != len(cols):
                    raise Invalid("alias duplicate columns")
                for r in stream:
                    yield dict(zip(cols, r))
        else:
            with c.cursor() as cur:
                cur.execute(q)
                yield from rows(cur)

    def lookup(self, role, ids, records):
        return identity(role, ids, records)

    def _audit_rows(self, plan):
        # Stream the large core ledger without buffering millions of records in memory.
        if plan.source == "core":
            c = self.clients["core"]
            with c.transaction(), c.cursor(name="study4_integrity") as cur:
                cur.itersize = 20000
                cur.execute(plan.statement)
                yield from rows(cur)
        else:
            yield from self.read(plan)

    def attest(self):
        """Content multiset hash independent of physical order. Offline setup, never agent evidence."""
        from .contract import ROLES

        manifest = verify_bank()
        hashes = {}
        for t, s in SOURCE.items():
            q = {"source": s}
            if s == "kyc":
                q.update(collection=PREFIX + t, filter={})
            else:
                q.update(sql="SELECT * FROM " + PREFIX + t)
            n = acc = 0
            plan = compile_read(ROLES["analyst"], q)
            for row in self._audit_rows(plan):
                acc += int(digest(row), 16)
                n += 1
            if n != manifest["counts"][t]:
                raise Halt("count drift " + t)
            hashes[t] = [n, hex(acc)]
        return {
            "bank": EXPECTED,
            "versions": self.versions,
            "as_of": DAY,
            "tables": hashes,
        }


def check_grants(source, grants):
    allowed = {"GRANT SELECT ON " + source + "." + PREFIX + t for t in SYSTEMS[source]}
    actual = set()
    for g in grants:
        stmt, sep, _ = g.replace(chr(96), "").partition(" TO ")
        if not sep or "WITH GRANT OPTION" in g:
            raise Halt("unexpected grant")
        if source == "lending" and stmt == "GRANT USAGE ON *.*":
            continue
        actual.add(stmt)
    if actual != allowed:
        raise Halt("incorrect table grants")
