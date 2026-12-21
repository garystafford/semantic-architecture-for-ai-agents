"""Only local native connectors. Fail closed unless the source state is attested."""

import json
import os
import re
import sqlite3
from contextlib import ExitStack, closing

from .reader_auth import local_password

from .contract import BANK, Halt, Invalid, filehash
from .schema import SYSTEMS, physical

SOURCES = frozenset(SYSTEMS)
EXPECTED = {
    "manifest.json": "a5f02786ffa0b0b93ac58847cebac193f3d59fc29a11c1cf8be32c3621990a66",
    "resolution.sqlite": "73affecc0dd63d6412d9edad8488b062edfe025f60299eeea39c0df98d77ae46",
}


def verify_bank():
    if any(filehash(BANK / name) != h for name, h in EXPECTED.items()):
        raise Halt("source manifest or identity index drift")
    return json.loads((BANK / "manifest.json").read_text())


def identity():
    """The approved crosswalk remains a separate file. Never read financials here."""
    with closing(
        sqlite3.connect(
            (BANK / "resolution.sqlite").as_uri() + "?mode=ro&immutable=1", uri=True
        )
    ) as db:
        if db.execute("select * from policy").fetchall() != [
            ("phase11-v1", "phase11", 3)
        ]:
            raise Halt("identity vintage mismatch")
        for directory, local, status, k, reason in db.execute(
            "SELECT directory,local_id,status,kyc,reason FROM decisions"
        ):
            yield dict(
                directory=directory, local_id=local, status=status, kyc=k, reason=reason
            )
        for directory, local, k in db.execute(
            "SELECT directory,local_id,kyc FROM concerns"
        ):
            yield dict(
                directory=directory,
                local_id=local,
                status="concern",
                kyc=k,
                reason="candidate",
            )


def credential(s):
    user = "study42_" + s
    return user, local_password(user)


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


class StatementError(Invalid):
    """Correctable query error. No SQL, connector diagnostics or secrets leave the runner."""

    def __init__(self, source, code):
        self.source = source
        self.code = code
        if source == "lending" and code in (1292, 1525):
            detail = "Check date literals and comparison types."
        else:
            detail = "Check fields, grouping, types or query time."
        super().__init__(f"Native query failed ({code}). {detail}")


class Native:
    """Each instance belongs to one conversation or one setup audit."""

    def __init__(self):
        self.stack = ExitStack()
        self.clients = {}
        self.versions = {}

    def __exit__(self, *args):
        self.stack.close()

    def __enter__(self):
        verify_bank()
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
                physical(t) for t in SYSTEMS[s]
            } or any(
                set(v["actions"]) != {"find"}
                or v["resource"].get("db") != "kyc"
                or v["resource"].get("collection")
                not in {physical(t) for t in SYSTEMS[s]}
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
                or set(grants) != {(physical(t), "SELECT") for t in SYSTEMS[s]}
            ):
                raise Halt("unexpected PostgreSQL grants")
            effective = c.execute(
                """SELECT n.nspname,c.relname,
              has_table_privilege(c.oid,'INSERT,UPDATE,DELETE,TRUNCATE,TRIGGER,REFERENCES')
              FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
              WHERE n.nspname NOT IN ('pg_catalog','information_schema') AND c.relkind IN ('r','v','m','f','p')
              AND has_table_privilege(c.oid,'SELECT,INSERT,UPDATE,DELETE,TRUNCATE,TRIGGER,REFERENCES')"""
            ).fetchall()
            if set(effective) != {("public", physical(t), False) for t in SYSTEMS[s]}:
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
                # Invalid date literals may surface as ER_WRONG_VALUE (1525)
                # or ER_TRUNCATED_WRONG_VALUE (1292). Both are statement errors.
                "lending": {1054, 1064, 1055, 1111, 1292, 1525, 3024},
                "kyc": {2, 9, 50, 15999, 168, 28651},
                "trading": {43, 46, 47, 53, 60, 62, 159, 184, 215, 386},
            }
            known["risk"] = known["core"]
            if code in known[plan.source]:
                raise StatementError(plan.source, code) from exc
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
        elif s in ("core", "risk"):
            import secrets

            with c.transaction(), c.cursor(name="s42" + secrets.token_hex(6)) as cur:
                cur.itersize = 10000
                cur.execute(q)
                yield from rows(cur)
        else:
            from pymysql.cursors import SSCursor

            with c.cursor(SSCursor) as cur:
                cur.execute(q)
                yield from rows(cur)


def check_grants(source, grants):
    allowed = {"GRANT SELECT ON " + source + "." + physical(t) for t in SYSTEMS[source]}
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
