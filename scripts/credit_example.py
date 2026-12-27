"""Source documents for the small, independently hand-reconcilable five-system case."""

from collections import defaultdict

from harbor.contract import MONTHS, OPEN, START, stamp


def records(start, count, seed, domain):
    rows = defaultdict(list)
    first = stamp(START)
    for k, name, cc, sector, parent in [
        ("A", "Alba Manufacturing SpA", "IT", "26", ""),
        ("B", "Alba Holdings Ltd", "GB", "64", "A"),
        ("C", "Alba Components Inc", "CA", "26", "B"),
        ("D", "River Transport LLC", "US", "49", ""),
    ]:
        info = (
            name,
            cc,
            "REG000" + k,
            "VAT000" + k,
            "1040" + k,
            "1994-04-10",
            "Town" + k,
        )
        rows["parties"].append(
            (
                k,
                name,
                "Alba" if parent else name,
                *info[1:5],
                info[6],
                info[5],
                "company",
                START,
                OPEN,
                first,
            )
        )
        for table, prefix in [
            ("customers", "C"),
            ("subjects", "R"),
            ("borrowers", "B"),
            ("counterparties", "T"),
        ]:
            rows[table].append(
                (prefix + k, *info, START, START, OPEN, first, "", "", 0)
            )
        for role, value in [
            ("registration", cc),
            ("headquarters", cc),
            ("activity", sector),
            ("site", cc),
            ("risk_country", cc),
        ]:
            rows["filings"].append(
                (k + role, k, role, value, "primary", START, OPEN, first, 1, "")
            )
        if parent:
            rows["edges"].append(
                ("E" + k, parent, k, "control", 8500, START, OPEN, first, 0)
            )
        rows["declarations"].append(
            (
                "D" + k,
                k,
                "complete" if parent else "none",
                "E" + k if parent else "",
                START,
                OPEN,
                first,
            )
        )
        rows["ratings"].append(
            (
                "V" + k,
                "R" + k,
                "BB" if k == "A" else "A",
                "HC-6-v1",
                "2025-10-01",
                stamp("2025-10-01"),
                "active",
                "",
                "stable",
            )
        )

    def register(kind, key, owner, bridge=""):
        rows[kind + "_register"].append(
            (key, owner, "USD", START, OPEN, "", "issued", bridge, first)
        )

    rows["limits"].append(
        (
            "L1",
            "RA",
            "group",
            "gross",
            1175,
            "USD",
            "approved",
            "CreditCommittee",
            START,
            OPEN,
            first,
            "",
        )
    )
    rows["pledges"].append(("SEC1", "property", "USD", START, 45000, first))
    for k, cap, legs in [
        ("C", 100000, [("North", 30000, 7000), ("South", 20000, 3000)]),
        ("D", 80000, [("East", 40000, 10000)]),
    ]:
        register("facility", "F" + k, "B" + k, "L" + k)
        rows["lines"].append(
            (
                "F" + k,
                "B" + k,
                "L" + k,
                "revolver",
                "USD",
                cap,
                OPEN,
                150,
                START,
                OPEN,
                first,
            )
        )
        rows["security"].append(("S" + k, "F" + k, "SEC1", START, OPEN, first))
        for branch, draw, weight in legs:
            account = "A" + branch
            register("account", account, "C" + k, "L" + k)
            rows["accounts"].append(
                (
                    account,
                    "C" + k,
                    "L" + k,
                    "USD",
                    branch,
                    "servicing",
                    START,
                    OPEN,
                    0,
                    first,
                )
            )
            rows["branches"].append(
                ("B" + account, account, branch, START, OPEN, first)
            )
            rows["holders"].append(
                ("H" + account, account, "C" + k, "owner", 10000, START, OPEN, first)
            )
            rows["weights"].append(
                (
                    "W" + branch,
                    "F" + k,
                    branch,
                    weight,
                    "AllocationBoard",
                    START,
                    OPEN,
                    first,
                )
            )
            for j, delta in enumerate([draw, 100, -100], 1):
                when = stamp("2025-12-0" + str(j))
                rows["postings"].append(
                    (
                        account,
                        j,
                        when,
                        when[:10],
                        delta,
                        "USD",
                        "reversal" if j == 3 else "draw",
                        2 if j == 3 else 0,
                        "working capital",
                        "",
                        when,
                    )
                )
            for d in MONTHS:
                vals = (
                    (draw, 3, draw + 100, 100, 1, 3)
                    if d >= "2025-12-31"
                    else (0, 0, 0, 0, 0, 0)
                )
                rows["statements"].append((account, d, *vals, stamp(d)))
    register("guarantee", "G1", "BA")
    rows["sureties"].append(("G1", "BA", "USD", 5000, "performance", OPEN, first))
    register("trade", "T1", "TB")
    rows["trades"].append(("T1", "TB", "swap", "Market", "USD", first))
    for d in MONTHS:
        rows["marks"].append(("T1", d, "USD", 15000, stamp(d)))
    return rows
