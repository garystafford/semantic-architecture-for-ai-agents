"""Create a separate book. Never drop, overwrite or reseed any table."""

from .contract import *
from .sources import Native, verify_bank
from .readers import provision
from esi.storage import relational, mongo, clickhouse
from evals.study4_v4.sources import Native as Original
from random import Random
import os

D = ROOT / "output/native/study4-v41-001"
IDS = """K41C2E6C503760455 K435B22F1720297D0 K78C6D6D04D0AF19F
K000686749913BF2F K004B5DD08DAE6B74 K00171FD009A833D0 K000E7A4B8CC008C6
K00172A162DBA5B1F K0056E84B04E9F34D K001D57FF6D0970C4
K003C190E747A4545 K001E03EBF8E9D790 K000C9CCE22CC032F""".split()


def rows():
    rng = Random(41003)

    def rid(t):
        return t + str(rng.randrange(1000, 9999))

    data = {t: [] for t in SOURCE}

    def put(t, *values):
        data[t].append(dict(zip(FIELDS_ALL[t], values, strict=True)))

    def m(x):
        return x * 1_000_000

    with Original() as db:
        kyc = db.clients["kyc"].kyc.e3_bank_parties
        people = {r["_id"]: r for r in kyc.find({"_id": {"$in": IDS}})}
        links = db.lookup(
            ROLES["analyst"], IDS, {"parties:" + k: v for k, v in people.items()}
        )
        assert all(r["status"] == "matched" for r in links)

        def local(i, d):
            return min(
                x["local_id"]
                for x in links
                if x["directory"] == d and x["kyc"] == IDS[i]
            )

        for i, k in enumerate(IDS):
            r = people[k]
            put("parties", k, r["legal_name"], r["jurisdiction"])
            for t in PARTIES:
                put(t, local(i, t), r["legal_name"])
    for a, b, kind, start, end in [
        (0, 1, "control", "2020-01-01", ""),
        (1, 2, "control", "2021-02-01", ""),
        (3, 4, "control", "2025-05-19", ""),
        (4, 12, "control", "2023-05-12", ""),
        (5, 6, "control", "2022-04-12", ""),
        (7, 8, "control", "2025-10-09", ""),
        (10, 11, "control", "2020-03-01", ""),
        (9, 6, "minority", "2025-04-08", ""),
        (0, 8, "control", "2022-02-09", "2024-06-30"),
        (10, 4, "minority", "2024-01-10", ""),
    ]:
        put("ownership", rid("R"), IDS[a], IDS[b], kind, start, end)
    lines = []
    amounts = [
        (42, 10, 4),
        (18, 6, 2),
        (15, 6, 1),
        (25, 10, 3),
        (18, 6, 1),
        (21, 8, 4),
        (11, 6, 2),
        (12, 8, 3),
        (9, 4, 1),
        (22, 8, 2),
        (16, 4, 1),
        (8, 6, -1),
        (6, 2, 1),
    ]
    limits = {
        0: (115, 20),
        3: (50, 10),
        4: (40, 9),
        5: (37, 12),
        7: (39, 8),
        8: (20, 5),
        9: (34, 14),
        10: (42, 12),
    }
    for i, (draw, free, mark) in enumerate(amounts):
        facility = rid("F")
        lines.append(facility)
        service = rid("LN")
        acc = rid("A")
        trade = rid("T")
        for date in ["2024-12-31", "2025-12-31"]:
            prior = int(date < "2025")
            put("lines", facility, local(i, "borrowers"), service, date, m(draw + free))
            put(
                "accounts",
                acc,
                local(i, "customers"),
                service,
                date,
                m(draw - prior * 2),
            )
            put("marks", trade, local(i, "counterparties"), date, m(mark - prior))
            if i in limits and (prior or i not in [4, 8]):
                ceiling, liq = limits[i]
                put(
                    "ceilings",
                    rid("P"),
                    local(i, "subjects"),
                    date,
                    m(ceiling - prior),
                    m(liq),
                )
    for provider, beneficiary, amount, expiry in [
        (4, 1, 12, ""),
        (7, 2, 5, ""),
        (6, 4, 15, ""),
        (3, 6, 10, ""),
        (10, 9, 8, ""),
        (9, 0, 40, "2025-03-01"),
        (1, 0, 11, ""),
        (9, 11, 9, "2024-06-30"),
    ]:
        put(
            "guarantees",
            rid("G"),
            local(provider, "borrowers"),
            lines[beneficiary],
            m(amount),
            "2023-01-01",
            expiry,
        )
    for t, rr in data.items():
        assert len({key(t, r) for r in rr}) == len(rr)
        rng.shuffle(rr)
    return data


def seed():
    os.umask(0o077)
    verify_bank()
    data = rows()
    with (D / "seed-digests.json").open("x") as f:
        json.dump(
            {
                t: [len(rr), hex(sum(int(digest(r), 16) for r in rr))]
                for t, rr in data.items()
            },
            f,
        )
    with mongo() as c:
        for t in SYSTEMS["kyc"]:
            c.kyc.create_collection(PREFIX + t).insert_many(data[t])
    for s in ["core", "risk", "lending"]:
        with relational(s) as c, c.cursor() as cur:
            for t in SYSTEMS[s]:
                cols = FIELDS_ALL[t]
                fields = ", ".join(
                    k
                    + (" BIGINT" if k.endswith("_usd") else " VARCHAR(160)")
                    + " NOT NULL"
                    for k in cols
                )
                cur.execute(
                    "CREATE TABLE "
                    + PREFIX
                    + t
                    + " ("
                    + fields
                    + ", PRIMARY KEY ("
                    + ",".join(KEYS[t])
                    + "))"
                )
                cur.executemany(
                    "INSERT INTO "
                    + PREFIX
                    + t
                    + " VALUES ("
                    + ",".join(["%s"] * len(cols))
                    + ")",
                    [tuple(r.values()) for r in data[t]],
                )
    with clickhouse() as c:
        for t in SYSTEMS["trading"]:
            cols = FIELDS_ALL[t]
            fields = ", ".join(
                k + (" Int64" if k.endswith("_usd") else " String") for k in cols
            )
            c.command(
                "CREATE TABLE trading."
                + PREFIX
                + t
                + " ("
                + fields
                + ") ENGINE=MergeTree ORDER BY ("
                + ",".join(KEYS[t])
                + ")"
            )
            c.insert(
                "trading." + PREFIX + t,
                [list(r.values()) for r in data[t]],
                column_names=list(cols),
            )
    print("Seeded isolated tables")
    for s in SYSTEMS:
        provision(s)
    verify()


def verify():
    with Native() as db:
        state = db.attest()
    assert state["tables"] == json.loads((D / "seed-digests.json").read_text())
    with (D / "sources.json").open("x") as f:
        json.dump(state, f, indent=2)
    print(
        "Verified", sum(v[0] for v in state["tables"].values()), "rows", digest(state)
    )


if __name__ == "__main__":
    seed()
