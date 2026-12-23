"""Isolated source-owner scenario. Never copied into either service image."""

import json
import subprocess
from random import Random

from esi.enterprise.resolve import resolve
from esi.enterprise.schema import PARTIES
from esi.enterprise.store import FIELDS, SOURCE, Snapshot
from esi.harbor.book_source import (
    EXTENSIONS,
    INVENTORIES,
    KYC,
    READER,
    SEED,
    SNAPSHOT,
    TABLES,
    BookSource,
    ensure,
    fingerprints,
)
from esi.harbor.source import DAY, canonical
from scripts.provision_native import admin, password

STAMP = "2025-12-30T10:00:00Z"
START = "2023-01-01"
END = "2029-12-31"


def population():
    data = {name: [] for name in TABLES}
    rng = Random(SEED)

    def key(letter):
        return letter + f"{rng.getrandbits(64):016X}"

    # Filings, office records, and directory evidence are generated before policies.
    for n, (name, cc, code, description, parent) in enumerate(
        [
            ("Calder Works", "GB", "28", "Machine tools", True),
            ("Bay Sales", "US", "46", "Machinery distribution", False),
            ("Strait Systems", "SG", "62", "Software services", False),
            ("Havel Technik", "DE", "28", "Machinery", True),
            ("Granite Drives", "US", "28", "Machine drives", True),
            ("Main Werke", "DE", "28", "Machine tools", False),
            ("Alpine Manufacturing Supply", "CH", "46", "Industrial wholesale", True),
        ]
    ):
        k = key("K")
        reg = f"{n + 1:09d}"
        tax = f"{cc}{reg}"
        post = f"{40000 + n}"
        formed = f"200{n}-01-02"
        city = f"District {n}"
        data["parties"].append(
            {
                "_id": k,
                "legal_name": name,
                "aliases": [name + " Ltd"],
                "registration": reg,
                "jurisdiction": cc,
                "tax_id": tax,
                "address": {"postal": post, "city": city},
                "incorporated": formed,
                "industry": "Industrial",
                "is_parent": parent,
            }
        )
        for table, fields in PARTIES.items():
            for _ in range(
                2 if (table, n) in [("subjects", 3), ("customers", 0)] else 1
            ):
                data[table].append(
                    dict(
                        zip(
                            fields,
                            [
                                key(table.upper()[0]),
                                name,
                                cc,
                                reg,
                                tax,
                                post,
                                formed,
                                city,
                                DAY,
                            ],
                            strict=True,
                        )
                    )
                )
        common = {
            "party": k,
            "valid_from": START,
            "valid_until": "",
            "recorded_at": STAMP,
            "supersedes": "",
            "approved": True,
        }
        data["registrations"].append(
            dict(_id=key("J"), code=cc, evidence=key("R"), **common)
        )
        data["activities"].append(
            dict(
                _id=key("V"),
                scheme="ISIC-5",
                code=code,
                designation="primary",
                description=description,
                evidence=key("F"),
                **common,
            )
        )
        if n == 6:
            data["activities"].append(
                dict(
                    _id=key("V"),
                    scheme="ISIC-5",
                    code="28",
                    designation="secondary",
                    description="Assembly",
                    evidence=key("F"),
                    **common,
                )
            )

    def party(n):
        return data["parties"][n]["_id"]

    for i, j, right, end in [
        (0, 1, "control", ""),
        (1, 2, "control", ""),
        (4, 5, "control", ""),
        (0, 3, "minority", ""),
        (4, 6, "control", "2025-12-30"),
    ]:
        data["ownership"].append(
            {
                "_id": key("E"),
                "holder": party(i),
                "investee": party(j),
                "right": right,
                "valid_from": START,
                "valid_until": end,
                "stake_bp": 7000 if right == "control" else 1200,
            }
        )
    for p in data["parties"]:
        data["disclosures"].append(
            {
                "_id": key("D"),
                "party": p["_id"],
                "as_of": DAY,
                "recorded_at": STAMP,
                "evidence": key("F"),
                "source": "KYC attestation",
                "status": "none" if p["is_parent"] else "complete",
                "edges": sorted(
                    e["_id"] for e in data["ownership"] if e["investee"] == p["_id"]
                ),
            }
        )

    def local(t, n, j=0):
        return [
            row[PARTIES[t][0]]
            for row in data[t]
            if row[PARTIES[t][3]] == data["parties"][n]["registration"]
        ][j]

    # Issue all independent native inventories first, including inactive obligations.
    def register(t, n, ccy, ref="", last=END, status="active", j=0):
        directory = INVENTORIES[t][-1]
        r = {
            "instrument_key": key(t.upper()[0]),
            "local_party": local(directory, n, j),
            "ccy": ccy,
            "start_day": START,
            "last_day": last,
            "early_end": "",
            "status": status,
            "source_release": SNAPSHOT,
            "servicing_ref": ref,
        }
        data[t].append(r)
        return r

    for n in range(7):
        ccy = "EUR" if n == 3 else "USD"
        ref = key("L")
        f = register("facility_register", n, ccy, ref, DAY if n == 0 else END)
        register("account_register", n, ccy, ref, f["last_day"])
        if n == 0:
            register("account_register", n, ccy, ref, DAY, j=1)
    register("guarantee_register", 0, "USD", last=DAY)
    register("guarantee_register", 0, "USD", last="2025-12-30", status="expired")
    register("trade_register", 4, "EUR")
    register("trade_register", 0, "USD", status="cancelled")

    # Amounts are native minor units. EUR 1 = USD 1.25 at this synthetic close.
    collateral = [key("P") for _ in range(6)]
    for ident in collateral:
        data["pledges"].append(
            {
                "pledge_id": ident,
                "ccy": "USD",
                "appraised_minor": 500000000,
                "asset_type": "property",
                "valued_on": DAY,
            }
        )
    for i, (r, m) in enumerate(
        zip(data["facility_register"], [35, 25, 15, 36, 30, 10, 25], strict=True)
    ):
        data["lines"].append(
            {
                "line_id": r["instrument_key"],
                "borrower_id": r["local_party"],
                "servicing_ref": r["servicing_ref"],
                "currency": r["ccy"],
                "committed_minor": m * 100000000,
                "pledge_id": collateral[max(0, i - 1)],
                "product": "revolver",
                "maturity": r["last_day"],
                "spread_bp": 155,
            }
        )
    for r, m in zip(
        data["account_register"], [10, 8, 17, 10, 20, 18, 6, 15], strict=True
    ):
        data["accounts"].append(
            {
                "account": r["instrument_key"],
                "cif": r["local_party"],
                "loan_ref": r["servicing_ref"],
                "ccy": r["ccy"],
                "closing_minor": m * 100000000,
                "branch": "001",
                "opened": START,
                "entry_count": 1,
            }
        )
    for r in data["guarantee_register"]:
        data["sureties"].append(
            {
                "guarantee_id": r["instrument_key"],
                "obligor": r["local_party"],
                "currency": r["ccy"],
                "face_minor": 500000000,
                "form": "payment",
                "expires": r["last_day"],
            }
        )
    r = data["trade_register"][0]
    for day, m in [("2025-12-30", 7), (DAY, 8)]:
        data["marks"].append(
            {
                "trade_id": r["instrument_key"],
                "cp_id": r["local_party"],
                "product": "FX forward",
                "ccy": r["ccy"],
                "exposure_minor": m * 100000000,
                "mark_date": day,
                "book": "corporate",
            }
        )
    for ccy, rate in [("EUR", 12500), ("USD", 10000)]:
        data["fx"].append({"ccy": ccy, "usd_per_10000": rate, "rate_date": DAY})
    for i, (n, grade, day, j) in enumerate(
        [
            (0, "BBB", "2024-09-30", 0),
            (0, "BB", "2025-10-01", 0),
            (1, "A", "2024-11-12", 0),
            (2, "B", DAY, 0),
            (3, "BB", "2024-09-30", 0),
            (3, "BBB", "2024-12-31", 1),
            (4, "B", "2025-12-15", 0),
            (5, "BB", "2025-02-01", 0),
            (6, "BB", "2025-03-15", 0),
            (0, "A", "2026-01-01", 0),
        ]
    ):
        ident = key("R")
        data["ratings"].append(
            {
                "review_id": ident,
                "subject_id": local("subjects", n, j),
                "effective": day,
                "grade": grade,
                "outlook": "stable",
            }
        )
        data["review_events"].append(
            {
                "review_id": ident,
                "scale_id": "HC-6-v1",
                "recorded_at": STAMP,
                "status": "active",
                "supersedes": data["ratings"][{1: 0, 5: 4, 9: 1}[i]]["review_id"]
                if i in (1, 5, 9)
                else "",
            }
        )
    data["ceilings"].append(
        {
            "policy_id": key("P"),
            "subject_id": local("subjects", 0),
            "valid_from": START,
            "valid_until": END,
            "cap_usd": 50000000,
        }
    )
    return data


class LocalBook(BookSource):
    def local_secret(self, user):
        return password(user)


def grant(db, system, reader=READER):
    user = reader + system
    tables = [db.prefix + t for t, s in TABLES.items() if s == system]
    pw = password(user)
    if system == "kyc":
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
    elif system == "trading":
        db.trades.command(
            f"CREATE USER {user} IDENTIFIED WITH sha256_password BY '{pw}' SETTINGS max_execution_time=30, readonly=1"
        )
        for t in tables:
            db.trades.command(f"GRANT SELECT ON trading.{t} TO {user}")
    elif system == "lending":
        stmt = f"CREATE USER '{user}'@'%' IDENTIFIED BY '{pw}';\n"
        stmt += "".join(
            f"GRANT SELECT ON lending.{t} TO '{user}'@'%';\n" for t in tables
        )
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
        ensure(
            subprocess.run(
                cmd, check=False, input=stmt.encode(), capture_output=True
            ).returncode
            == 0,
            "Cannot provision book reader",
        )
    else:
        from psycopg import sql

        c = db.sql[system]
        c.execute(
            sql.SQL(
                "CREATE ROLE {} LOGIN PASSWORD {} NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT"
            ).format(sql.Identifier(user), sql.Literal(pw))
        )
        c.execute(f"ALTER ROLE {user} SET default_transaction_read_only = on")
        for t in tables:
            c.execute(f"GRANT SELECT ON public.{t} TO {user}")
        c.commit()


def install(home):
    """A collision stops creation. Rechecks may only reuse an exact sealed snapshot."""
    folder = home / "book"
    data = population()
    meta = {
        "snapshot": SNAPSHOT,
        "seed": SEED,
        "as_of": DAY,
        "tables": fingerprints(data),
    }
    regular = set(TABLES) - set(EXTENSIONS) - set(KYC[2:])
    ensure(all(t in SOURCE for t in regular), "No native writer")
    for t, rows in data.items():
        if t not in KYC:
            fields = FIELDS[t] if t in FIELDS else EXTENSIONS[t][1]
            ensure(
                all(set(r) == set(fields) for r in rows),
                "Unexpected input schema: " + t,
            )
    if not (folder / "manifest.json").exists():
        from scripts.provision_native import HOME as config

        ensure(
            (config / "mongo_admin.secret").is_file()
            and config.stat().st_mode & 0o077 == 0,
            "Missing private admin configuration",
        )
        for system in set(TABLES.values()):
            ensure(
                not (config / (READER + system + ".secret")).exists(),
                "Existing book reader",
            )
        with admin() as client:
            ensure(
                not client.kyc.command("usersInfo", READER + "kyc")["users"],
                "KYC reader collision",
            )
        with Snapshot(SNAPSHOT).open() as db:
            db.folder = folder
            db.create()
            for t in KYC[2:]:
                db.kyc.create_collection(db.prefix + t)
            for t, (system, fields) in EXTENSIONS.items():
                name = db.prefix + t
                if system == "trading":
                    db.trades.command(
                        f"CREATE TABLE {name} ({','.join(f + ' String' for f in fields)}) ENGINE=MergeTree ORDER BY instrument_key"
                    )
                    db.trades.insert(
                        name,
                        [[r[f] for f in fields] for r in data[t]],
                        column_names=list(fields),
                    )
                else:
                    with db.sql[system].cursor() as cur:
                        cur.execute(
                            f"CREATE TABLE {name} ({','.join(f + ' VARCHAR(150) NOT NULL' for f in fields)},PRIMARY KEY ({fields[0]}))"
                        )
                        cur.executemany(
                            f"INSERT INTO {name} VALUES ({','.join(['%s'] * len(fields))})",
                            [tuple(r[f] for f in fields) for r in data[t]],
                        )
            for t in KYC[2:]:
                db.kyc[db.prefix + t].insert_many(data[t])
            for t in sorted(regular):
                db.write(t, data[t])
            for c in db.sql.values():
                c.commit()
            for system in sorted(set(TABLES.values())):
                grant(db, system)
            (folder / "manifest.json").write_text(canonical(meta))
    ensure(
        json.loads((folder / "manifest.json").read_text()) == meta,
        "Unexpected source version",
    )
    with LocalBook(folder).open() as reader:
        live = reader.collect({})
        ensure(fingerprints(live) == meta["tables"], "Native source mismatch")
        if not (folder / "resolution.sqlite").exists():
            resolve(reader)
    return live
