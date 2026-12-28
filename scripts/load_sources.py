"""Append-only publisher for separate synthetic releases. Never import from a runtime."""

import gzip
import hashlib
import os
import secrets
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path

from esi.enterprise.store import Snapshot
from harbor import credit_catalog as credit
from harbor.contract import (
    FIELDS,
    INTS,
    KEYS,
    MONTHS,
    REGISTERS,
    SOURCE,
    canonical,
    digest,
    require,
)
from harbor.native import fingerprint, partition, quote, root
from scripts.generate_sources import build, reference_rows
from scripts.provision_native import admin


def private(path):
    if not path.exists():
        with path.open("x") as f:
            f.write(secrets.token_hex(32))
    require(path.stat().st_mode & 0o077 == 0, "secret permissions")
    return path.read_text().strip()


def schema(name):
    if credit.expanded(name):
        return SOURCE | credit.SOURCE, FIELDS | credit.FIELDS
    return SOURCE, FIELDS


def grant_lending(stmt):
    if os.getenv("HARBOR_SOURCE_DOCKER") == "1":
        # Only the first-time provisioning job can write this private spool.
        # The launcher streams it to MySQL's local administrator inside Lending.
        with (root() / "operator/lending-bootstrap.sql").open("a") as out:
            print(stmt, file=out)
        return
    cmd = [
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
    require(
        subprocess.run(
            cmd, input=stmt.encode(), capture_output=True, check=False
        ).returncode
        == 0,
        "lending reader",
    )


def grant(db, source):
    user = db.name + "_" + source
    tables = [db.prefix + t for t, s in schema(db.name)[0].items() if s == source]
    pw = private(root() / "secrets" / user)
    if source == "kyc":
        with admin() as client:
            role = user + "_find"
            client.kyc.command(
                "createRole",
                role,
                privileges=[
                    {"resource": {"db": "kyc", "collection": t}, "actions": ["find"]}
                    for t in tables
                ],
                roles=[],
            )
            client.kyc.command("createUser", user, pwd=pw, roles=[role])
    elif source == "trading":
        db.trades.command(
            f"CREATE USER {user} IDENTIFIED WITH sha256_password BY '{pw}' SETTINGS readonly=1"
        )
        for t in tables:
            db.trades.command(f"GRANT SELECT ON trading.{t} TO {user}")
    elif source == "lending":
        stmt = f"CREATE USER '{user}'@'%' IDENTIFIED BY '{pw}';\n" + "".join(
            f"GRANT SELECT ON lending.{t} TO '{user}'@'%';\n" for t in tables
        )
        grant_lending(stmt)
    else:
        from psycopg import sql

        c = db.sql[source]
        c.execute(
            sql.SQL(
                "CREATE ROLE {} LOGIN PASSWORD {} NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT"
            ).format(sql.Identifier(user), sql.Literal(pw))
        )
        c.execute(f"ALTER ROLE {user} SET default_transaction_read_only = on")
        for t in tables:
            c.execute(f"GRANT SELECT ON public.{t} TO {user}")
        c.commit()


def create(db):
    require(
        not any(n.startswith(db.prefix) for n in db.kyc.list_collection_names()),
        "KYC table exists",
    )
    for t, s in schema(db.name)[0].items():
        name = db.prefix + t
        if s == "kyc":
            db.kyc.create_collection(name).create_index("packet")
            continue
        fields = ["packet"] + schema(db.name)[1][t]

        def dtype(f, s=s, t=t):
            if f == "input_version":
                return "TEXT"
            is_num = (
                f in (credit.NUMBERS if t in credit.FIELDS else INTS) or f == "packet"
            )
            if s == "trading":
                return "Int64" if is_num else "String"
            return "BIGINT" if is_num else "VARCHAR(96)"

        specs = ",".join(
            quote(f, s) + " " + dtype(f) + ("" if s == "trading" else " NOT NULL")
            for f in fields
        )
        key = ",".join(
            quote(f, s) for f in (KEYS[t] if t in KEYS else [fields[1], "recorded"])
        )
        if s == "trading":
            db.trades.command(
                f"CREATE TABLE {name} ({specs}) ENGINE=MergeTree ORDER BY (packet,{key})"
            )
        else:
            with db.sql[s].cursor() as c:
                c.execute(f"CREATE TABLE {name} ({specs}, PRIMARY KEY ({key}))")
                c.execute(f"CREATE INDEX {name}_packet ON {name}(packet)")
            db.sql[s].commit()


def write(db, t, num, rows):
    if not rows:
        return
    s = schema(db.name)[0][t]
    name = db.prefix + t
    fs = schema(db.name)[1][t]
    if s == "kyc":
        db.kyc[name].insert_many(
            [dict(zip(fs, v, strict=True), packet=num) for v in rows]
        )
    elif s == "trading":
        db.trades.insert(name, [(num, *v) for v in rows], column_names=["packet"] + fs)
    else:
        with db.sql[s].cursor() as c:
            if s == "lending":
                c.executemany(
                    f"INSERT INTO {name} VALUES ({','.join(['%s'] * (1 + len(fs)))})",
                    [(num, *r) for r in rows],
                )
            else:
                with c.copy(f"COPY {name} FROM STDIN") as w:
                    for r in rows:
                        w.write_row((num, *r))


def omit_observations(contracts, rows, manifest, packet, gaps):
    """A statement omission carries its independently issued sequence watermark."""
    gaps = list(map(tuple, gaps))
    require(len(gaps) == len(set(gaps)), "duplicate declared gap")
    for table, identity, day in gaps:
        require(
            table in ("statements", "marks") and day in MONTHS, "unapproved omission"
        )
        matched = [row for row in contracts[table] if row[:2] == (identity, day)]
        require(len(matched) == 1, "missing or revised issuance evidence")
        require(rows[table].count(matched[0]) == 1, "missing corresponding observation")
        if table == "statements":
            count = matched[0][FIELDS[table].index("entries")]
            expected = sorted(
                r[1]
                for r in contracts["postings"]
                if r[0] == identity and r[2][:10] <= day
            )
            require(
                expected == list(range(1, count + 1)),
                "gap has no independent entry proof",
            )
            manifest["entry_controls"].setdefault(day, {})[identity] = count
        rows[table].remove(matched[0])
    if gaps:
        manifest["declared_gaps"][str(packet)] = gaps


def main(name, domain, n, seed, producer=build, declared_gaps=None, *, treasury=None):
    os.umask(0o077)
    where = partition(name)
    where.mkdir(mode=0o700, parents=True)
    (root() / "secrets").mkdir(mode=0o700, exist_ok=True)
    stage = root() / "private" / name
    stage.mkdir(mode=0o700, parents=True)
    tic = time.monotonic()
    operational = os.getenv("HARBOR_OPERATIONAL") == "1"
    control = len if operational else fingerprint
    bank = name.startswith("h16v5port") or name in os.getenv(
        "HARBOR_PORTFOLIOS", ""
    ).split(",")
    producer_options = {}
    if bank and producer is build:
        from scripts.credit_bank import originate

        producer = originate
        producer_options["release"] = name
    elif credit.expanded(name) and producer is build:
        from scripts.credit_data import contracts

        producer = contracts
    n = int(n)
    seed = int(seed)
    require(domain in ("corporate", "retail", "cases") and 0 < n <= 25000, "domain")
    m = {
        "name": name,
        "domain": domain,
        "groups": n,
        "admit_reconstruction": True,
        "months": MONTHS,
        "schema": digest(FIELDS),
        "parts": {},
        "entry_controls": {},
        "declared_gaps": {},
        "counts": Counter(),
    }
    (stage / "source-config.json").write_text(
        canonical(
            {
                "seed": seed,
                "scale": n,
                "domain": domain,
                "source": hashlib.sha256(
                    Path("scripts/generate_sources.py").read_bytes()
                ).hexdigest(),
                "producer": producer.__module__,
                "producer_sha": hashlib.sha256(
                    Path(sys.modules[producer.__module__].__file__).read_bytes()
                ).hexdigest(),
            }
        )
    )
    columns = schema(name)[1]
    if operational:
        m.update(operational=True, generation=secrets.token_hex(16))
    if credit.expanded(name):
        from scripts.credit_data import extend

        require(domain == "corporate", "credit schema requires corporate release")
        m["credit"] = credit.INVENTORY
        from harbor.contract import dateplus

        m["watermarks"] = {
            s: dateplus(MONTHS[-1], 1) + "T00:00:00Z" for s in set(SOURCE.values())
        }
    with Snapshot(name).open() as db:
        create(db)
        for j in range(0, n, 125):
            i = j // 125
            # Issue register files first, in a separate deterministic source-owner pass.
            contracts = producer(
                j, min(125, n - j), int(seed), domain, **producer_options
            )
            issued_contracts = {t: control(contracts[t]) for t in REGISTERS}
            (stage / f"{i}.issued").write_text(canonical(issued_contracts))
            for t in REGISTERS:
                write(db, t, i, contracts[t])
            for conn in db.sql.values():
                conn.commit()
            gaps = (declared_gaps or {}).get(str(i), [])
            rows = producer(j, min(125, n - j), int(seed), domain, **producer_options)
            omit_observations(contracts, rows, m, i, gaps)
            del contracts
            if i == 0:
                if treasury is not None:
                    rows["fx"] = list(treasury(seed))
                elif bank:
                    from scripts.credit_bank import rates

                    rows["fx"] = list(rates(seed))
                else:
                    rows["fx"] = reference_rows()
            if credit.expanded(name):
                extend(rows, j, seed, bank=bank)
            if operational:
                # Keep the issuing owner's instructions separately for offline reconciliation.
                with gzip.open(
                    stage / f"{i}.instructions.gz", "xt", compresslevel=1
                ) as stream:
                    for table in sorted(columns):
                        for item in rows[table]:
                            stream.write(canonical([table, item]) + "\n")
            issued = {t: control(rows[t]) for t in columns}
            (stage / f"{i}.control").write_text(canonical(issued))
            for t in columns:
                if t in REGISTERS:
                    require(issued_contracts[t] == issued[t], "issuance mismatch")
                else:
                    write(db, t, i, rows[t])
                m["counts"][t] += len(rows[t])
            for conn in db.sql.values():
                conn.commit()
            m["parts"][str(i)] = issued
            if i % 10 == 0:
                print(
                    "staged",
                    name,
                    i,
                    "postings",
                    m["counts"]["postings"],
                    int(time.monotonic() - tic),
                    flush=True,
                )
        for s in sorted(set(SOURCE.values())):
            grant(db, s)
    (where / "inventory.json").write_text(canonical(m))
    print(
        "loaded", name, dict(m["counts"]), round(time.monotonic() - tic, 1), flush=True
    )


if __name__ == "__main__":
    main(*sys.argv[1:])
