"""Provision this local demo without resetting data or existing credentials.

No business data writes. New principals only. Stops on collisions. Passwords are
retained separately from source code. Use the same private files for recovery.
"""

import os
import secrets
import subprocess
import sys
from pathlib import Path

from pymongo import MongoClient

from esi.enterprise.store import SYSTEMS
from esi.storage import clickhouse, relational

HOME = Path.home() / ".config" / "enterprise-semantic-intelligence"


def password(label):
    f = HOME / (label + ".secret")
    if not f.exists():
        with f.open("x") as w:
            w.write(secrets.token_hex(32) + "\n")
    if f.is_symlink() or f.stat().st_mode & 0o077 or f.stat().st_uid != os.getuid():
        raise RuntimeError("unsafe credential location")
    value = f.read_text().strip()
    if len(value) != 64 or any(v not in "abcdef0123456789" for v in value):
        raise RuntimeError("invalid local secret")
    return value


def admin():
    return MongoClient(
        "127.0.0.1",
        27018,
        username="esi_local_admin",
        authSource="admin",
        password=password("mongo_admin"),
        serverSelectionTimeoutMS=5000,
    )


def bootstrap_kyc():
    """For a fresh authenticated volume. Never toggle authorization."""
    if (HOME / "mongo_admin.secret").exists():
        with admin() as client:
            if client.kyc.command("usersInfo", "esi_app")["users"]:
                print("KYC app user already configured")
                return
    else:
        # MongoDB's localhost exception allows only the first administrator here.
        js = """const p = require('fs').readFileSync(0, 'utf8').trim()
        db.getSiblingDB('admin').createUser({user:'esi_local_admin', pwd:p, roles:['root']})"""
        result = subprocess.run(
            [
                "docker",
                "compose",
                "-f",
                "compose.data-sources.yaml",
                "exec",
                "-T",
                "kyc",
                "mongosh",
                "--quiet",
                "--norc",
                "--eval",
                js,
            ],
            input=password("mongo_admin").encode(),
            capture_output=True,
            check=False,
        )
        if result.returncode:
            raise RuntimeError("first MongoDB administrator could not be created")
    with admin() as c:
        c.kyc.command(
            "createUser", "esi_app", pwd=password("mongo_app"), roles=["readWrite"]
        )
    print("KYC app login initialized")


def provision(s):
    user = "study4_" + s
    tables = ["e3_bank_" + t for t in SYSTEMS[s]]
    pw = password(user)
    if s in ("core", "risk"):
        from psycopg import sql

        with relational(s) as c:
            c.execute(
                sql.SQL(
                    "CREATE ROLE {} LOGIN PASSWORD {} NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS"
                ).format(sql.Identifier(user), sql.Literal(pw))
            )
            c.execute(f"ALTER ROLE {user} SET default_transaction_read_only = on")
            c.execute(f"ALTER ROLE {user} SET statement_timeout = 30000")
            for t in tables:
                c.execute(f"GRANT SELECT ON public.{t} TO {user}")
    elif s == "lending":
        account = "'study4_lending'@'%'"
        stmt = f"CREATE USER {account} IDENTIFIED BY '{pw}';\n"
        for t in tables:
            stmt += f"GRANT SELECT ON lending.{t} TO {account};\n"
        command = [
            "docker",
            "compose",
            "-f",
            "compose.data-sources.yaml",
            "exec",
            "-T",
            "lending",
            "sh",
            "-c",
            'MYSQL_PWD="$MYSQL_ROOT_PASSWORD" exec mysql -u root',
        ]
        result = subprocess.run(
            command, input=stmt.encode(), capture_output=True, check=False
        )
        if result.returncode:
            raise RuntimeError("MySQL provisioning failed")
    elif s == "trading":
        with clickhouse() as c:
            c.command(
                f"CREATE USER {user} IDENTIFIED WITH sha256_password BY '{pw}' SETTINGS max_execution_time=30, readonly=1"
            )
            for t in tables:
                c.command(f"GRANT SELECT ON trading.{t} TO {user}")
    elif s == "kyc":
        with admin() as c:
            if not set(tables) <= set(c.kyc.list_collection_names()):
                raise RuntimeError("bank missing")
            if c.kyc.command("usersInfo", user)["users"]:
                raise RuntimeError("reader already exists")
            c.kyc.command(
                "createRole",
                "study4_find",
                privileges=[
                    {"resource": {"db": "kyc", "collection": t}, "actions": ["find"]}
                    for t in tables
                ],
                roles=[],
            )
            c.kyc.command("createUser", user, pwd=pw, roles=["study4_find"])
    print("Provisioned", user, flush=True)


if __name__ == "__main__":
    os.umask(0o077)
    HOME.mkdir(mode=0o700, parents=True, exist_ok=True)
    if (
        HOME.is_symlink()
        or HOME.stat().st_mode & 0o077
        or HOME.stat().st_uid != os.getuid()
    ):
        raise SystemExit("unsafe credential directory")
    for source in sys.argv[1:]:
        if source == "bootstrap-kyc":
            bootstrap_kyc()
            continue
        if source not in SYSTEMS:
            raise SystemExit("expected a source name")
        try:
            provision(source)
        except (
            Exception
        ) as exc:  # noqa: BLE001 - never print commands containing passwords
            raise SystemExit(
                f"{source} stopped: {type(exc).__name__}, code {getattr(exc, 'code', None)}. Inspect roles before resuming."
            ) from None
