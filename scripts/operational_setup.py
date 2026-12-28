"""Provision change journals and capability-specific logins on a fresh private simulation."""

import hashlib
import json
import os
from pathlib import Path

from esi.enterprise.store import Snapshot
from harbor.contract import canonical, require
from harbor.native import check_name, root
from scripts.load_sources import grant_lending, private
from scripts.provision_native import admin

SYSTEMS = ("core", "risk", "lending", "trading", "kyc")


def read_secret(path):
    require(path.is_file() and not path.is_symlink(), "Missing or linked secret")
    value = private(path)
    require(value, "Empty secret")
    return value


def write_secret(path, values):
    # Never overwrite a live secret or silently mix two installations.
    content = canonical(values)
    if path.exists() or path.is_symlink():
        require(read_secret(path) == content, "Existing secret mismatch")
    else:
        with path.open("x") as f:
            f.write(content)


def prepare_secrets(keys, releases, mid):
    read_secret(keys / "graph")
    readers = {}
    for release in releases:
        for source in ("kyc", "core", "risk", "lending", "trading"):
            user = release + "_" + source
            readers[user] = read_secret(keys / user)
    grants = {}
    for role in (
        "analyst",
        "aggregate",
        "aggregate2",
        "relationship",
        "retail",
        "combined",
        "scenario",
        "denied",
    ):
        path = keys / ("user-" + role)
        require(not path.is_symlink(), "Linked role token")
        token = private(path)
        grants[hashlib.sha256(token.encode()).hexdigest()] = role
    write_secret(keys / "grants.json", grants)
    write_secret(keys / f"readers-{mid}.json", readers)


def install(name, workers):
    table = "e3_" + check_name(name) + "_journal"
    view = table + "_notices"
    with Snapshot(name).open() as db:
        for source in SYSTEMS:
            reader = name + "_" + source
            owner = "w_" + reader
            worker = "n_" + reader
            pw = private(root() / "operator" / (owner + ".secret"))
            workers[worker] = secret = private(root() / "secrets" / worker)
            if source == "kyc":
                with admin() as client:
                    base = client.kyc
                    base[table].create_index("pos", unique=True)
                    if view not in base.list_collection_names():
                        base.command(
                            "create",
                            view,
                            viewOn=table,
                            pipeline=[{"$project": {"_id": 0, "pos": 1, "notice": 1}}],
                        )
                    for user, p, allowed, collection in [
                        (owner, pw, ["insert", "find"], table),
                        (worker, secret, ["find"], view),
                    ]:
                        if not base.command("usersInfo", user)["users"]:
                            base.command(
                                "createRole",
                                user,
                                privileges=[
                                    {
                                        "resource": {
                                            "db": "kyc",
                                            "collection": collection,
                                        },
                                        "actions": allowed,
                                    }
                                ],
                                roles=[],
                            )
                            base.command("createUser", user, pwd=p, roles=[user])
                    role = reader + "_find"
                    base.command(
                        "grantPrivilegesToRole",
                        role,
                        privileges=[
                            {
                                "resource": {"db": "kyc", "collection": table},
                                "actions": ["find"],
                            }
                        ],
                    )
            elif source == "trading":
                run = db.trades.command
                run(
                    f"CREATE TABLE IF NOT EXISTS {table} (pos UInt64, payload String, notice String) ENGINE=MergeTree ORDER BY pos"
                )
                for user, p in [(owner, pw), (worker, secret)]:
                    run(
                        f"CREATE USER IF NOT EXISTS {user} IDENTIFIED WITH sha256_password BY '{p}'"
                    )
                run(f"GRANT SELECT, INSERT ON trading.{table} TO {owner}")
                run(f"GRANT SELECT ON trading.{table} TO {reader}")
                run(f"GRANT SELECT(pos,notice) ON trading.{table} TO {worker}")
            elif source == "lending":
                stmt = f"""CREATE TABLE IF NOT EXISTS lending.{table} (pos BIGINT PRIMARY KEY,payload LONGTEXT NOT NULL,notice LONGTEXT NOT NULL) ENGINE=InnoDB;
                CREATE USER IF NOT EXISTS '{owner}'@'%' IDENTIFIED BY '{pw}';
                CREATE USER IF NOT EXISTS '{worker}'@'%' IDENTIFIED BY '{secret}';
                GRANT SELECT,INSERT ON lending.{table} TO '{owner}'@'%';
                GRANT SELECT ON lending.{table} TO '{reader}'@'%';
                GRANT SELECT(pos,notice) ON lending.{table} TO '{worker}'@'%';"""
                grant_lending(stmt)
            else:
                con = db.sql[source]
                con.execute(
                    f"CREATE TABLE IF NOT EXISTS {table} (pos BIGINT PRIMARY KEY,payload TEXT NOT NULL,notice TEXT NOT NULL)"
                )
                for user, p in [(owner, pw), (worker, secret)]:
                    if not con.execute(
                        "select 1 from pg_roles where rolname=%s", (user,)
                    ).fetchone():
                        con.execute(f"CREATE ROLE {user} LOGIN PASSWORD '{p}'")
                con.execute(f"GRANT SELECT,INSERT ON {table} TO {owner}")
                con.execute(f"GRANT SELECT ON {table} TO {reader}")
                con.execute(f"GRANT SELECT(pos,notice) ON {table} TO {worker}")
                con.commit()


def session_keys():
    (root() / "access/suspended").mkdir(mode=0o700, exist_ok=True)

    directory = root() / "secrets"
    keys = {}
    for prefix in ("user-", "login-"):
        for path in directory.glob(prefix + "*"):
            secret = private(path)
            keys[hashlib.sha256(secret.encode()).hexdigest()] = secret
    write_secret(root() / "access/session-keys.json", keys)


def setup():
    os.umask(0o077)
    require(
        os.environ.get("HARBOR_OPERATIONAL") == "1"
        and os.environ.get("COMPOSE_PROJECT_NAME") == "harbor7-data",
        "isolated profile required",
    )
    meta = json.loads(
        (root() / "bundles" / os.environ["APP_BUNDLE"] / "manifest.json").read_text()
    )
    require(meta.get("operational"), "new generation required")
    for folder in ("control", "host", "access", "receipts", "register", "heartbeat"):
        (root() / folder).mkdir(mode=0o700, exist_ok=True)
    keys = root() / "secrets"
    private(keys / "publisher")
    prepare_secrets(keys, meta["releases"], meta["release_id"])
    policy = root() / "access/permissions.json"
    if not policy.exists():
        grants = json.loads((keys / "grants.json").read_text())
        identities = {}
        for account, role in (
            ("credit.analyst", "analyst"),
            ("risk.officer", "combined"),
        ):
            token = private(keys / ("login-" + account))
            identities[account] = {
                "token": token,
                "password": private(keys / ("password-" + account)),
            }
            grants[hashlib.sha256(token.encode()).hexdigest()] = role
        write_secret(keys / "accounts.json", identities)
        write_secret(
            policy,
            {
                "grants": grants,
                "issuers": [
                    hashlib.sha256(private(keys / "user-combined").encode()).hexdigest()
                ],
                "revoked": [],
                "refresh": [],
            },
        )
    accounts = json.loads((keys / "accounts.json").read_text())
    if all(isinstance(v, str) for v in accounts.values()):
        accounts = {
            u: {"token": v, "password": private(keys / ("password-" + u))}
            for u, v in accounts.items()
        }
    write_secret(keys / "web-users.json", accounts)
    session_keys()
    workers = {}
    for name in meta["releases"]:
        from scripts.risk_proposal import install as setup_approval

        install(name, workers)
        setup_approval(name)
        print("Provisioned", name, flush=True)
    write_secret(keys / "notices.json", workers)
    with Path(os.getenv("HARBOR_SETUP_ENV", ".env")).open("a") as f:
        for key, value in {
            "GRAPH_VERSION": meta["graph"],
            "MANIFEST_ID": meta["release_id"],
            "EXPLORER_UID": os.getuid(),
            "ANALYST_UID": os.getuid(),
            "ANALYST_GID": os.getgid(),
        }.items():
            if key not in os.environ:
                print(key, value, sep="=", file=f)
            else:
                require(os.environ[key] == str(value), "wrong environment generation")


if __name__ == "__main__":
    setup()
