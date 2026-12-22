"""Unscored, private controls against a running full deployment with five native stores."""

import asyncio
import json
import os
import secrets
import sys

from demo.analyst import Client
from hc16.contract import canonical, require
from hc16.native import Reader, root

DAY = "2025-12-31"


async def validate(full):
    os.umask(0o077)
    folder = root() / ("checks-" + secrets.token_hex(4))
    folder.mkdir()
    print(folder)
    a = Client("combined")
    b = Client("combined", a.headers["X-Interaction"], "MCP")
    corporate = Client("analyst")
    retail = Client("retail", channel="MCP")
    trace = [a, b, corporate, retail]
    receipts = {}

    async def execute(c, plan):
        r = await c.call("query", plan=plan, idempotency_key=secrets.token_urlsafe())
        require("ticket" in r, str(r)[:90])
        while True:
            s = await c.call("status", ticket=r["ticket"])
            if s.get("state") == "completed":
                break
            require(s.get("state") in ("queued", "running"), str(s)[:150])
            await asyncio.sleep(2 if s.get("partitions", 0) > 10 else 0.5)
        out = await c.call("page", ticket=r["ticket"])
        require("rows" in out, "expected page")
        return out

    try:
        cat = await a.call("discover")
        name = next(n for n, d in cat["populations"].items() if d == "corporate")
        persons = next(n for n, d in cat["populations"].items() if d == "retail")
        proofs = root() / "private" / name
        expected = json.loads((proofs / "reconciliation.json").read_text())
        base = {
            "release": name,
            "as_of": DAY,
            "interpretation": "Independent release reconciliation",
        }
        if full:
            if full != "movements":
                plan = dict(
                    base,
                    source="groups",
                    select={
                        "gross": "$gross_usd",
                        "known": "$known_usd",
                        "head": "$party",
                    },
                    measures={
                        "n": ["count"],
                        "scope": ["book_share", "gross"],
                        "known": ["sum", "known"],
                    },
                )
                out = await execute(a, plan)
                r = out["rows"][0]
                assert r["n"] == expected["native"]["roots"]
                assert out["summary"]["book_usd"] == expected["book_usd"][DAY]
                assert (
                    r["known"] + out["summary"]["unassigned_usd"]
                    == out["summary"]["book_usd"]
                )
                receipts["full_book"] = {
                    "roots": r["n"],
                    "attributed": r["known"],
                    **out["summary"],
                }
                print(
                    "PASS full book",
                    r["n"],
                    out["summary"]["book_usd"],
                    out["summary"]["seconds"],
                )
            if full in ("all", "movements"):
                plan = dict(
                    base,
                    source="movements",
                    page_size=100,
                    since="2025-12-01",
                    where=[
                        "and",
                        ["eq", "$parent_country", "DE"],
                        ["ne", "$party", "$root"],
                        ["lt", "$movement_minor", 0],
                        [
                            "any",
                            "lines",
                            "f",
                            [
                                "and",
                                ["gt", "$f.maturity", DAY],
                                ["le", "$f.maturity", "2026-03-31"],
                            ],
                        ],
                    ],
                    select={
                        "party": "$party",
                        "shared": [
                            "if",
                            [
                                "any",
                                "lines",
                                "f",
                                [
                                    "and",
                                    ["gt", "$f.maturity", DAY],
                                    ["le", "$f.maturity", "2026-03-31"],
                                    "$f.shared",
                                ],
                            ],
                            "$party",
                            "",
                        ],
                    },
                )
                out = await execute(b, plan)
                rows = list(out["rows"])
                t = next(
                    x["response"]["ticket"]
                    for x in reversed(b.trace)
                    if x["operation"] == "query"
                )
                while out["next"]:
                    out = await b.call("page", ticket=t, cursor=out["next"])
                    rows.extend(out["rows"])
                hits = len({r["party"] for r in rows})
                subset = len({r["shared"] for r in rows} - {""})
                assert (hits, subset) == (
                    expected["native"]["movement_customers"],
                    expected["native"]["shared_customers"],
                )
                receipts["all_movements"] = {"customers": hits, "shared": subset}
                print("PASS full movement", hits, subset)
            return
        assert (
            name not in (await retail.call("discover"))["releases"]
            and persons not in (await corporate.call("discover"))["releases"]
        )
        assert "error" in await corporate.call(
            "find", name=persons, kind="parties", q="", as_of=DAY
        )
        assert "error" in await retail.call(
            "query", plan=dict(base, source="parties"), idempotency_key="blocked"
        )
        print("PASS retail and corporate boundary")
        with Reader(persons).open({"core"}) as db:
            obs = db.read_part(0, ["accounts", "postings", "holders"])
            deposit = next(
                x
                for x in obs["accounts"]
                if x["product"] == "deposit"
                and any(
                    p["account"] == x["account"] and p["booked"][:10] <= DAY
                    for p in obs["postings"]
                )
            )
            events = sorted(
                (
                    p
                    for p in obs["postings"]
                    if p["account"] == deposit["account"] and p["booked"][:10] <= DAY
                ),
                key=lambda p: p["seq"],
            )
        entries = await execute(
            retail,
            dict(
                base,
                release=persons,
                source="postings",
                subjects=[deposit["account"]],
                page_size=100,
                order=["seq"],
            ),
        )
        assert [r["delta"] for r in entries["rows"]] == [
            r["delta"] for r in events
        ] and entries["summary"]["sources"] == ["core"]
        receipts["deposit"] = {
            "entries": len(events),
            "sources": entries["summary"]["sources"],
        }
        print("PASS Core-only postings", len(events))
        examples = json.loads((proofs / "movement-checks.json").read_text())
        selected = [p[0] for p in examples]
        plan = dict(
            base,
            source="movements",
            subjects=selected,
            since="2025-12-01",
            select={
                "party": "$party",
                "ccy": "$currency",
                "delta": "$movement_minor",
                "group_delta": "$group_movement_minor",
                "shared": [
                    "any",
                    "lines",
                    "f",
                    [
                        "and",
                        ["gt", "$f.maturity", DAY],
                        ["le", "$f.maturity", "2026-03-31"],
                        "$f.shared",
                    ],
                ],
            },
            page_size=100,
        )
        out = await execute(b, plan)
        asserted = {
            (r["party"], r["ccy"]): [r["delta"], r["group_delta"], r["shared"]]
            for r in out["rows"]
        }
        assert all(asserted[x[0], x[1]] == x[2:] for x in examples)
        receipts["movements"] = {
            "examples": len(examples),
            "sources": out["summary"]["sources"],
        }
        print("PASS coupled movement and shared facilities", len(examples))
        hits = await a.call("find", name=name, kind="parties", q="", as_of=DAY, limit=5)
        ids = [x["id"] for x in hits["rows"]]
        plan = dict(
            base,
            source="parties",
            subjects=ids,
            select={
                "id": "$party",
                "cc": "$country",
                "grade": "$grade",
                "amount": "$gross_usd",
                "drawn": "$drawn_usd",
                "undrawn": "$undrawn_usd",
                "activity": "$activity",
            },
        )
        out = await execute(a, plan)
        assert {r["id"] for r in out["rows"]} == set(ids)
        assert out["rows"] == (await execute(b, plan))["rows"]
        print("PASS arbitrary customers, REST and MCP", len(ids))
        t = (
            await a.call(
                "query", plan=dict(base, source="groups"), idempotency_key="broad"
            )
        )["ticket"]
        assert (await b.call("cancel", ticket=t))["state"] == "cancelled"
        assert (await a.call("status", ticket=t))[
            "state"
        ] == "cancelled" and "error" in await a.call("page", ticket=t)
        print("PASS cross-transport cancellation")
    finally:
        (folder / "traces.json").write_text(canonical([c.trace for c in trace]))
        (folder / "summary.json").write_text(canonical(receipts))


if __name__ == "__main__":
    asyncio.run(validate(sys.argv[1] if len(sys.argv) > 1 else None))
