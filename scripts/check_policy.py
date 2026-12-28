"""Read-only acceptance checks via Harbor's real REST and MCP clients. No AI calls."""

import argparse
import asyncio
import json
from pathlib import Path

from demo.analyst import Client
from harbor.contract import digest, require
from scripts.credit_checks import read

BANK = "h16v5port2"
DAY = "2025-12-31"
BORROWER = "R1a7bfbca6b33cf45"
PARENT = "Bennett Motor Group Ltd"
COMPANIES = [
    "BayDelta Technology F2527A Ltd",
    "LakeStone Logistics 7F4498 Ltd",
    "CoastCoral Labs 476DA0 Ltd",
    "BrightLarch Motors 01C32B Ltd",
]


async def verify(stage, baseline, destination):
    client = Client("combined")
    info = await client.call("discover", source="parties", as_of=DAY)
    policy = info["business_policy"]
    evidence = {
        "manifest": info["release_id"],
        "edition": policy["edition"],
        "binding": policy["binding"],
        "basis": policy["basis"],
        "checks": {},
    }

    def check(key, actual, expected):
        ok = actual == expected
        evidence["checks"][key] = {"actual": actual, "expected": expected, "pass": ok}
        print(key, "PASS" if ok else "FAIL", str(actual)[:350], flush=True)

    async def report(src, cols="", extra=None, c=client, **kw):
        select = {k: "$" + k for k in cols.split()} | (extra or {})
        rows, ticket, summary = await read(c, src, BANK, select=select, **kw)
        if summary.get("binding"):
            require(summary["binding"] == policy["binding"], "cross-edition result")
        evidence.setdefault("reports", []).append(
            {
                "source": src,
                "channel": c.channel,
                "rows": len(rows),
                "sources": summary["sources"],
                "fingerprint": digest(rows),
                "inventory": summary["inventory_version"],
                "graph": summary["graph_version"],
            }
        )
        return rows, ticket, summary

    async def lookup(q):
        hits = await client.call("find", name=BANK, q=q, kind="parties", as_of=DAY)
        require(len(hits["rows"]) == 1, "ambiguous lookup " + q)
        return hits["rows"][0]["id"]

    full = stage == "primary"
    joint = stage == "joint"
    party = await lookup(BORROWER)
    parent = await lookup(PARENT)
    fields = "party name registration jurisdiction grade grade_issue drawn_usd undrawn_usd commitment_usd utilization_pct busiest_product busiest_pct primary_utilization_pct liable_utilization_pct gross_usd control_path"
    extra = {
        "outlook": ["argmax", "ratings", "r", "$r.effective", "$r.outlook"],
        "guarantees": ["sum", "sureties", "g", "$g.gross_usd"],
        "positive": ["sum", "trades", "t", "$t.gross_usd"],
    }
    people, t, summary = await report(
        "parties", fields, extra, subjects=[] if full else [party]
    )
    p = next(r for r in people if r["party"] == party)
    details = (
        await client.call("explain", ticket=t, index=people.index(p) % 100)
        if not full
        else None
    )
    check("basis", summary["definition"]["basis"], "liable" if joint else "primary")
    check("edition", summary["definition"]["edition"], policy["edition"])
    check(
        "utilization",
        [
            p[k]
            for k in [
                "utilization_pct",
                "busiest_pct",
                "primary_utilization_pct",
                "liable_utilization_pct",
            ]
        ],
        [43.48, 52.37, 38.93, 43.48] if joint else [38.93, 40.41, 38.93, 43.48],
    )
    check(
        "rating",
        [p["grade"], p["grade_issue"]],
        [None, "stale"] if stage == "rating" else ["BBB+", None],
    )
    if details:
        check(
            "explain",
            [
                details["coverage"]["definition"]["edition"],
                len(details["support"]["included_facilities"]),
                len(details["support"]["excluded_joint_only"]),
            ],
            [policy["edition"], 3 if joint else 2, 0 if joint else 1],
        )
    evidence["borrower"] = p
    if full:
        check(
            "Q1 borrower",
            [
                p[k]
                for k in [
                    "name",
                    "jurisdiction",
                    "grade",
                    "outlook",
                    "commitment_usd",
                    "drawn_usd",
                    "undrawn_usd",
                    "positive",
                ]
            ],
            [
                "FernCoast Industries 21FDB3 Ltd",
                "FR",
                "BBB+",
                ["negative"],
                75036576,
                29209795,
                45826781,
                671730,
            ],
        )
        lines, _, _ = await report(
            "lines",
            "facility owner currency product drawn_usd undrawn_usd commitment_usd utilization_pct",
            subjects=[party],
        )
        check(
            "Q1 facilities",
            sorted(
                [
                    [
                        r[k]
                        for k in [
                            "currency",
                            "commitment_usd",
                            "drawn_usd",
                            "undrawn_usd",
                            "utilization_pct",
                        ]
                    ]
                    for r in lines
                    if r["owner"] == party
                ]
            ),
            [
                ["CHF", 40866822, 16513306, 24353516, 40.41],
                ["SGD", 34169754, 12696489, 21473265, 37.16],
            ],
        )
        four = [r for r in people if r["name"] in COMPANIES]
        check("Q2 candidates", len(four), 4)
        matched = [
            r
            for r in four
            if r["jurisdiction"] == "ES" and r["outlook"] == ["negative"]
        ]
        check(
            "Q2 borrowers",
            sorted(
                [
                    [
                        r[k]
                        for k in [
                            "name",
                            "grade",
                            "drawn_usd",
                            "undrawn_usd",
                            "guarantees",
                            "positive",
                        ]
                    ]
                    for r in matched
                ]
            ),
            [
                [COMPANIES[0], "BBB+", 19220272, 31590248, 320407, 757256],
                [COMPANIES[1], "A", 30514984, 11245191, 1296747, 1087138],
            ],
        )
        check("Q2 undrawn", sum(r["undrawn_usd"] for r in matched), 42835439)
    groups, t, s = await report(
        "groups",
        "party gross_usd members drawn_usd acquired_members acquired_drawn_usd acquired_share_pct",
        subjects=[] if full else [parent],
    )
    group = next(r for r in groups if r["party"] == parent)
    check(
        "Q3 acquisition",
        [
            group[k]
            for k in [
                "members",
                "acquired_members",
                "acquired_drawn_usd",
                "drawn_usd",
                "acquired_share_pct",
            ]
        ],
        (
            [11, 3, 61153780, 295989485, 20.66]
            if joint
            else [11, 3, 60813974, 268383620, 22.66]
        ),
    )
    if full:
        old = {
            r["party"]: r["gross_usd"]
            for item in json.loads(baseline.read_text())
            if item["operation"] == "page"
            for r in item["out"]["rows"]
        }
        new = {r["party"]: r["gross_usd"] for r in groups}
        check(
            "portfolio",
            [
                len(groups),
                len(old),
                sum(x or 0 for x in new.values()),
                sum(new.get(k) == v for k, v in old.items()),
                digest(new),
            ],
            [258, 258, 54938327539, 258, digest(old)],
        )
        check(
            "five sources",
            s["sources"],
            ["Fuseki", "core", "kyc", "lending", "risk", "trading"],
        )
        acquired = [
            r
            for r in people
            if r["control_path"]
            and r["control_path"].endswith("WindHill Labs 9A5927 Ltd → " + PARENT)
        ]
        check(
            "Q3 members",
            sorted([[r["name"], r["drawn_usd"]] for r in acquired]),
            [
                ["CoralStone Distribution 6965F9 Ltd", 5975152],
                ["LarchRiver Distribution D3DB47 Ltd", 54108920],
                ["WindHill Labs 9A5927 Ltd", 729902],
            ],
        )
        edges, _, _ = await report(
            "edges",
            "holder investee valid_from right disputed",
            where=["eq", "$holder", parent],
        )
        check(
            "Q3 effective",
            [
                r["valid_from"]
                for r in edges
                if r["investee"] in {x["party"] for x in acquired}
                and r["right"] == "control"
                and not r["disputed"]
            ],
            ["2025-12-15"],
        )
        paths = {r["party"]: r["control_path"] for r in people}
        amounts = []
        for src, k, v in [
            ("lines", "facility", "Ff867a1475dc13904"),
            ("sureties", "guarantee", "Gc250a7949fefb994"),
            ("trades", "trade", "T5acdf0e42382ba3c"),
        ]:
            (row,), _, _ = await report(
                src, k + " owner gross_usd", where=["eq", "$" + k, v]
            )
            amounts.append([paths[row["owner"]], row["gross_usd"]])
        path = "LakeBirch Labs CB7760 Ltd → LakeSun Networks 612D7A Ltd → " + p["name"]
        check(
            "Q4 owner paths and amounts",
            amounts,
            [
                [path, 101247280],
                [path, 1303336],
                [
                    "CoastCoral Labs 476DA0 Ltd → RiverLarch Logistics 66A1FD Ltd → FernMaple Energy 9C3E4F Ltd → "
                    + p["name"],
                    23498,
                ],
            ],
        )
    if stage in ("primary", "joint", "rollback"):
        decisions, _, _ = await report("group_decisions")
        matches = [
            r
            for r in decisions
            if r["mode"] == "control"
            and r["prior_members_minor"] is not None
            and r["prior_members_minor"] <= r["cap_minor"] < r["observed_minor"]
        ]
        check(
            "Q5 limit",
            [
                [
                    r[k]
                    for k in [
                        "company",
                        "prior_members_minor",
                        "observed_minor",
                        "membership_effect_minor",
                        "cap_minor",
                        "excess_minor",
                        "escalation",
                    ]
                ]
                for r in matches
            ],
            [
                [
                    "OakLarch Foods 5F8559 Ltd",
                    2624706928,
                    3393375410,
                    768668482,
                    3000000000,
                    393375410,
                    "Credit Risk review",
                ]
            ],
        )
        check(
            "Q5 decisions",
            [len(decisions), sum(r["status"] == "review" for r in decisions)],
            [767, 5],
        )
    rows, _, s = await report("counterparty_risk")
    count = 0 if stage == "run" else 546
    check(
        "Q6 sets",
        s["portfolio"],
        {
            "population": 627,
            "reportable": count,
            "unverified": 33,
            "unavailable": 594 - count,
            "coverage_pct": 87.08 if count else 0,
            "approved": 577,
            "approved_without_offset": 31,
        },
    )
    check(
        "Q6 amounts",
        [
            len({r["netting"] for r in rows}),
            sum(r["future_minor"] is not None for r in rows),
        ],
        [627, count],
    )
    if full:
        c = Client("combined", channel="MCP")
        (other,), ticket, _ = await report(
            "parties", fields, extra, c, subjects=[party]
        )
        proof = await c.call("explain", ticket=ticket, index=0)
        check(
            "MCP and REST",
            [
                other == p,
                proof["coverage"]["definition"]["edition"],
                len(proof["support"]["excluded_joint_only"]),
            ],
            [True, policy["edition"], 1],
        )
    destination.write_text(json.dumps(evidence, indent=2, ensure_ascii=False) + "\n")
    require(
        all(r["pass"] for r in evidence["checks"].values()), "acceptance discrepancy"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "stage", choices=["primary", "joint", "rating", "run", "rollback"]
    )
    parser.add_argument("baseline", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    require(not args.destination.exists(), "use a fresh evidence destination")
    asyncio.run(verify(**vars(args)))
