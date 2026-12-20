"""Five real source adapters. Seed replaces only the named demo tables/collections."""

import os
from contextlib import contextmanager

from .data import AS_OF, PRIMARY_KEYS, START, transactions

# Explicit source schemas. The same domain intentionally has different local field names.
SCHEMA = {
    "core": {
        "balances": {
            "account_id": "text",
            "customer_code": "text",
            "facility_ref": "text",
            "balance_usd": "int",
        }
    },
    "lending": {
        "facilities": {
            "facility_ref": "text",
            "borrower_code": "text",
            "registration_ref": "text",
            "commitment_usd": "int",
            "collateral_ref": "text",
        },
        "guarantees": {
            "guarantee_id": "text",
            "obligor_ref": "text",
            "guarantee_usd": "int",
        },
        "collateral": {"collateral_ref": "text", "value_usd": "int"},
    },
    "trading": {
        "positions": {
            "position_id": "text",
            "counterparty_code": "text",
            "registration_number": "text",
            "exposure_usd": "int",
        }
    },
    "risk": {
        "limits": {
            "limit_id": "text",
            "risk_party_code": "text",
            "party_registration": "text",
            "limit_usd": "int",
        }
    },
}


@contextmanager
def relational(system):
    if system == "lending":
        import pymysql

        conn = pymysql.connect(
            host="127.0.0.1",
            port=int(os.getenv("ESI_MYSQL_PORT", "3307")),
            user="esi",
            password="esi_local_only",
            database="lending",
        )
    else:
        import psycopg

        port = int(
            os.getenv(
                f"ESI_{system.upper()}_PORT", "5433" if system == "core" else "5434"
            )
        )
        conn = psycopg.connect(
            host="127.0.0.1",
            port=port,
            user="esi",
            password="esi_local_only",
            dbname=system,
        )
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def mongo():
    from pymongo import MongoClient

    from .local_auth import local_password

    return MongoClient(
        "127.0.0.1",
        int(os.getenv("ESI_MONGO_PORT", "27018")),
        username="esi_app",
        password=os.getenv("ESI_MONGO_APP_PASSWORD") or local_password("mongo_app"),
        authSource="kyc",
        serverSelectionTimeoutMS=5000,
    )


def clickhouse():
    import clickhouse_connect

    return clickhouse_connect.get_client(
        host="127.0.0.1",
        port=int(os.getenv("ESI_CLICKHOUSE_PORT", "8124")),
        username="esi",
        password="esi_local_only",
        database="trading",
    )


def seed(data, history=0, random_seed=42):
    """Destructive reseed of dedicated local demo tables; no arbitrary SQL inputs."""
    if not 0 <= history <= (AS_OF - START).days + 1:
        raise ValueError("Invalid transaction history length")
    with mongo() as client:
        for name in ("entities", "relationships"):
            collection = client["kyc"][name]
            collection.delete_many({})
            collection.create_index(PRIMARY_KEYS[name], unique=True)
            if name == "entities":
                collection.create_index("registry", unique=True)
                collection.create_index("legal_name")
            else:
                collection.create_index("parent")
            rows = data["kyc"][name]
            for offset in range(0, len(rows), 5000):
                collection.insert_many([dict(r) for r in rows[offset : offset + 5000]])
    for system in ("core", "lending", "risk"):
        with relational(system) as conn, conn.cursor() as cur:
            if system == "core":
                cur.execute(
                    "CREATE TABLE IF NOT EXISTS balances (account_id VARCHAR(255) PRIMARY KEY, customer_code VARCHAR(255) NOT NULL, facility_ref VARCHAR(255) NOT NULL, balance_usd BIGINT NOT NULL CHECK (balance_usd >= 0))"
                )
                cur.execute("""CREATE TABLE IF NOT EXISTS transactions (
                        account_id VARCHAR(255) REFERENCES balances(account_id),
                        seq INTEGER CHECK (seq > 0), posted DATE NOT NULL,
                        delta_usd BIGINT NOT NULL CHECK (delta_usd <> 0),
                        PRIMARY KEY (account_id, seq))""")
                cur.execute("DELETE FROM transactions")
            for table, fields in SCHEMA[system].items():
                columns = ", ".join(
                    f"{k} {'BIGINT' if t == 'int' else 'VARCHAR(255)'} NOT NULL"
                    for k, t in fields.items()
                )
                if system != "core":
                    cur.execute(
                        f"CREATE TABLE IF NOT EXISTS {table} ({columns}, PRIMARY KEY ({PRIMARY_KEYS[table]}))"
                    )
                cur.execute(f"DELETE FROM {table}")
                if system != "lending":
                    with cur.copy(
                        f"COPY {table} ({', '.join(fields)}) FROM STDIN"
                    ) as writer:
                        for row in data[system][table]:
                            writer.write_row(tuple(row[k] for k in fields))
                elif data[system][table]:
                    cur.executemany(
                        f"INSERT INTO {table} ({', '.join(fields)}) VALUES ({', '.join(['%s'] * len(fields))})",
                        [tuple(r[k] for k in fields) for r in data[system][table]],
                    )
            if system == "core":
                cur.execute(
                    "CREATE INDEX IF NOT EXISTS balance_facility ON balances(facility_ref)"
                )
                with cur.copy(
                    "COPY transactions (account_id, seq, posted, delta_usd) FROM STDIN"
                ) as writer:
                    for entry in transactions(
                        data["core"]["balances"], history, random_seed
                    ):
                        writer.write_row(entry)
            elif system == "risk":
                cur.execute(
                    "CREATE INDEX IF NOT EXISTS limit_party ON limits(party_registration)"
                )
    client = clickhouse()
    try:
        for table, fields in SCHEMA["trading"].items():
            columns = ", ".join(
                f"{k} {'Int64' if t == 'int' else 'String'}" for k, t in fields.items()
            )
            client.command(
                f"CREATE TABLE IF NOT EXISTS {table} ({columns}) ENGINE=MergeTree ORDER BY {next(iter(fields))}"
            )
            client.command(f"TRUNCATE TABLE {table}")
            if data["trading"][table]:
                client.insert(
                    table,
                    [tuple(r[k] for k in fields) for r in data["trading"][table]],
                    column_names=list(fields),
                )
    finally:
        client.close()


def check_history(history):
    """Reconcile counts and signed balances in PostgreSQL, without shipping history to RDF."""
    with relational("core") as conn, conn.cursor() as cur:
        cur.execute(
            """
        SELECT count(*), coalesce(sum(n),0), count(*) FILTER (
            WHERE coalesce(n,0) <> %s OR (%s > 0 AND (
                total <> balance_usd OR first_seq <> 1 OR last_seq <> %s
                OR earliest < %s OR latest <> %s)))
        FROM balances LEFT JOIN (
            SELECT account_id, count(*) n, sum(delta_usd) total, min(seq) first_seq,
                   max(seq) last_seq, min(posted) earliest, max(posted) latest
            FROM transactions GROUP BY account_id
        ) t USING (account_id)
        """,
            (history, history, history, START, AS_OF),
        )
        accounts, count, errors = cur.fetchone()
        if errors:
            raise ValueError(f"Unreconciled accounts: {errors} of {accounts}")
        return int(count)


def kyc_scope(db, name):
    """Bound graph construction to the requested control closure at enterprise scale."""
    roots = list(db.entities.find({"legal_name": name}, {"_id": 0}).limit(2))
    if len(roots) != 1:
        raise ValueError("Provide an exact, unique legal name")
    seen = {roots[0]["registry"]}
    frontier = seen.copy()
    edges = []
    while frontier:
        batch = list(
            db.relationships.find(
                {"parent": {"$in": list(frontier)}, "kind": "control"}, {"_id": 0}
            )
        )
        edges.extend(batch)
        frontier = {r["child"] for r in batch} - seen
        seen.update(frontier)
    # Retain minority evidence without traversing it for consolidation.
    minority = list(
        db.relationships.find(
            {"parent": {"$in": list(seen)}, "kind": "minority"}, {"_id": 0}
        )
    )
    edges.extend(minority)
    seen.update(r["child"] for r in minority)
    return {
        "entities": list(
            db.entities.find({"registry": {"$in": list(seen)}}, {"_id": 0})
        ),
        "relationships": edges,
    }


def load(entity=None):
    """Read a complete snapshot, or just one entity and its controlled companies."""
    with mongo() as client:
        db = client["kyc"]
        kyc = (
            kyc_scope(db, entity)
            if entity is not None
            else {
                name: list(db[name].find({}, {"_id": 0}))
                for name in ("entities", "relationships")
            }
        )
    data = {"kyc": kyc}
    regs = [r["registry"] for r in kyc["entities"]]
    filters = {
        "facilities": ("registration_ref", regs),
        "guarantees": ("obligor_ref", regs),
        "limits": ("party_registration", regs),
    }
    for system in ("lending", "core", "risk"):
        data[system] = {}
        with relational(system) as conn, conn.cursor() as cur:
            for table, fields in SCHEMA[system].items():
                query = f"SELECT {', '.join(fields)} FROM {table}"
                values = []
                if entity is not None:
                    column, values = filters[table]
                    if not values:
                        data[system][table] = []
                        continue
                    query += f" WHERE {column} IN ({','.join(['%s'] * len(values))})"
                cur.execute(query, values)
                rows = [dict(zip(fields, row)) for row in cur]
                data[system][table] = rows
                if table == "facilities" and entity is not None:
                    filters["balances"] = (
                        "facility_ref",
                        [r["facility_ref"] for r in rows],
                    )
                    filters["collateral"] = (
                        "collateral_ref",
                        list({r["collateral_ref"] for r in rows}),
                    )
    client = clickhouse()
    try:
        fields = SCHEMA["trading"]["positions"]
        query = f"SELECT {', '.join(fields)} FROM positions"
        if entity is not None:
            query += " WHERE registration_number IN {regs:Array(String)}"
        data["trading"] = {
            "positions": list(
                client.query(
                    query, parameters={"regs": regs} if entity is not None else None
                ).named_results()
            )
        }
    finally:
        client.close()
    return data


class DatabaseBank:
    """Load only the chosen group's RDF graph for each tool call."""

    def find(self, query):
        import re

        from .semantic import node

        with mongo() as client:
            pattern = {"$regex": re.escape(query), "$options": "i"}
            rows = (
                client.kyc.entities.find({"legal_name": pattern})
                .sort("legal_name", 1)
                .limit(50)
            )
            return [
                {
                    "entity_id": str(node("entity", r["registry"])),
                    "name": r["legal_name"],
                }
                for r in rows
            ]

    def analyze(self, group_id, collateral_haircut_pct=0):
        from urllib.parse import unquote

        from .semantic import SemanticBank

        with mongo() as client:
            row = client.kyc.entities.find_one(
                {"registry": unquote(group_id.rsplit("/", 1)[-1])}
            )
        if not row:
            raise ValueError("Unknown entity ID")
        return SemanticBank(load(row["legal_name"])).analyze(
            group_id, collateral_haircut_pct
        )
