"""Optional business-event replay. No resolver or grader calls in this module."""

import sqlite3
from contextlib import closing
from random import Random

from ..enterprise.schema import AS_OF
from ..enterprise.synthetic import group

DAY = str(AS_OF)


def build_feeds(path, seed, numbers):
    """Generate synthetic credentials and historical onboarding files separately."""
    if path.exists():
        raise FileExistsError(path)
    with closing(sqlite3.connect(path)) as con:
        con.executescript("""
        CREATE TABLE registry(country TEXT, registration TEXT, certificate TEXT UNIQUE,
            PRIMARY KEY(country,registration));
        CREATE TABLE credentials(directory TEXT, local_id TEXT, certificate TEXT,
            issued TEXT, expires TEXT, PRIMARY KEY(directory, local_id));
        CREATE TABLE history(directory TEXT, local_id TEXT,country TEXT, registration TEXT, tax TEXT,
            verified TEXT, expires TEXT, revoked TEXT, PRIMARY KEY(directory,local_id));
        """)
        ids = {}
        authority = Random(f"registry/{seed}")

        def observe(table, ident, cc, reg, tax):
            if (cc, reg) not in ids:
                ids[cc, reg] = f"BR-{authority.getrandbits(80):020X}"
            rng = Random(f"evidence/{seed}/{table}/{ident}")
            cert, prior = rng.random(), rng.random()
            if cert < 0.4:
                value = ids[cc, reg] if rng.random() > 0.025 else "unknown"
                expires = "2025-06-30" if rng.random() < 0.08 else "2026-06-30"
                con.execute(
                    "INSERT INTO credentials VALUES (?,?,?,?,?)",
                    (table, ident, value, "2025-01-01", expires),
                )
            if prior < 0.5:
                expires = "2025-03-31" if rng.random() < 0.12 else "2026-03-31"
                revoked = "2025-09-01" if rng.random() < 0.05 else ""
                con.execute(
                    "INSERT INTO history VALUES (?,?,?,?,?,?,?,?)",
                    (table, ident, cc, reg, tax, "2024-04-01", expires, revoked),
                )

        for number in numbers:
            group(number, seed, observe=observe)
        con.executemany(
            "INSERT INTO registry VALUES (?,?,?)",
            [(c, r, v) for (c, r), v in ids.items()],
        )
        con.commit()


def unique_index(master, field):
    result = {}
    for k, row in master.items():
        key = row["jurisdiction"], row[field]
        result[key] = k if key not in result else None
    return result


def crosswalk(path, master, inputs):
    """Verify each candidate independent of the supplied local ID. Preserve all decisions."""
    reg = unique_index(master, "registration")
    tax = unique_index(master, "tax_id")
    evidence = {}
    with closing(sqlite3.connect(path)) as con:
        con.execute(
            """CREATE TABLE verified(directory TEXT, local_id TEXT, kyc TEXT, method TEXT,
            verified TEXT, expires TEXT, PRIMARY KEY(directory,local_id,method))"""
        )

        def record(t, i, k, method, start, end):
            if (t, i) not in inputs:
                raise ValueError("Feed does not belong to this snapshot")
            if k and start <= DAY <= end:
                con.execute(
                    "INSERT INTO verified VALUES (?,?,?,?,?,?)",
                    (t, i, k, method, start, end),
                )
                evidence.setdefault((t, i), {})[method] = k

        for (
            t,
            i,
            c,
            r,
            start,
            end,
        ) in con.execute(
            """SELECT directory,local_id,country,registration,issued,expires
                 FROM credentials JOIN registry USING(certificate)"""
        ):
            record(t, i, reg.get((c, r)), "certificate", start, end)
        for t, i, c, r, tid, start, end, revoked in con.execute(
            "SELECT * FROM history"
        ):
            k = tax.get((c, tid))
            if (not revoked or revoked > DAY) and k == reg.get((c, r)):
                record(t, i, k, "onboarding", start, end)
        con.commit()
    return evidence
