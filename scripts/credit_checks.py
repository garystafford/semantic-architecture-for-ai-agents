"""Read-only checks of published credit records and the five-source worked case."""

import asyncio
import secrets
import sys
from collections import Counter

from demo.analyst import Client
from scripts.credit_bank import BANK


async def read(client, source, release=BANK, day="2025-12-31", **fields):
    p = {
        "source": source,
        "as_of": day,
        "interpretation": "Check " + source,
        "release": release,
        "page_size": 100,
        **fields,
    }
    response = await client.call("query", plan=p, idempotency_key=secrets.token_hex(16))
    assert "ticket" in response, response
    ticket = response["ticket"]
    page = await client.result(ticket)
    assert "rows" in page, page
    rows = page["rows"][:]
    while page.get("next"):
        page = await client.call("page", ticket=ticket, cursor=page["next"])
        assert "rows" in page, page.get("error", "missing result page")
        rows.extend(page["rows"])
    assert len(rows) == page["total"]
    print(
        client.channel,
        source,
        len(rows),
        dict(Counter(r.get("status") for r in rows)),
        flush=True,
    )
    return rows, ticket, page["summary"]


async def worked(c):
    key = "h16worked"
    rows, ticket, summary = await read(
        c,
        "groups",
        key,
        subjects=["A"],
        select={
            n: "$" + n
            for n in [
                "name",
                "grade",
                "country",
                "section",
                "members",
                "drawn_usd",
                "undrawn_usd",
                "gross_usd",
                "limit_usd",
                "headroom_usd",
            ]
        },
    )
    print(rows, summary.get("sources"), flush=True)
    assert len(rows) == 1
    r = rows[0]
    assert (r["country"], r["section"], r["grade"], r["members"]) == (
        "IT",
        "C",
        "BB",
        3,
    )
    assert (
        r["drawn_usd"],
        r["undrawn_usd"],
        r["gross_usd"],
        r["limit_usd"],
        r["headroom_usd"],
    ) == (500, 500, 1200, 1175, -25)
    assert {"kyc", "core", "trading", "risk", "lending", "Fuseki"} <= set(
        summary["sources"]
    )
    for pct, expected in [(10, (1150, 25, False)), (0, (1200, -25, True))]:
        a = await c.call(
            "assess", ticket=ticket, cursor="", index=0, reduce_undrawn_pct=pct
        )
        assert (a["hypothetical_usd"], a["headroom_usd"], a["breach"]) == expected, a
    rows, _, _ = await read(
        c,
        "groups",
        key,
        subjects=["A"],
        select={"name": "$name", "gross_usd": "$gross_usd"},
        reduction_pct=10,
    )
    assert len(rows) == 1 and (
        rows[0]["hypothetical_usd"],
        rows[0]["projected_headroom_usd"],
        rows[0]["projected_breach"],
    ) == (1150, 25, False), rows
    family, _, _ = await read(
        c, "allocations", key, subjects=["A"], subject_scope="group_members"
    )
    rows, _, _ = await read(c, "allocations", key, subjects=["C"])
    assert rows == family and rows, (rows, family)
    print(rows, flush=True)
    assert sorted(x["allocated_usd"] for x in rows) == [350, 650]
    rows, _, _ = await read(
        c,
        "groups",
        key,
        where=[
            "and",
            ["eq", "$country", "IT"],
            ["eq", "$grade", "BB"],
            ["eq", "$section", "C"],
        ],
        select={"gross": "$gross_usd"},
        measures={"book": ["book_share", "gross"], "peer": ["peer_share", "gross"]},
    )
    assert rows == [{"book": 60, "peer": 100}], rows
    rows, _, _ = await read(
        c,
        "groups",
        key,
        select={"shared": "$collateral_usd"},
        measures={"union": ["sum", "shared"]},
    )
    assert rows == [{"union": 450}], rows
    rows, _, _ = await read(c, "postings", key, subjects=["ANorth"])
    assert len(rows) == 3 and sum(r["delta"] for r in rows) == 30000, rows
    print("Five-source case passed", flush=True)


async def selected_company(c):
    async def party(name):
        result = await c.call(
            "find",
            name=BANK,
            kind="parties",
            q=name,
            as_of="2025-12-31",
            offset=0,
        )
        (match,) = [r["id"] for r in result["rows"] if r["name"] == name]
        return match

    assert await party("Bennett Motor Group Ltd") == "Pd1467948e616a26f"
    name = "AshAsh Energy A58E8B Ltd"
    selected = [await party(name)]
    rows, _, _ = await read(
        c, "parties", subjects=selected, select={"name": "$name", "country": "$country"}
    )
    assert rows == [{"name": name, "country": "US"}], rows
    rows, _, _ = await read(c, "facility_capacity", subjects=selected)
    # The updated source register adds AshAsh as a co-borrower on the AUD line.
    # Its 21,353,624.38 commitment less 5,500,288.46 drawn has no reserved use.
    assert sorted(
        (r["facility"], r["currency"], r["available_minor"]) for r in rows
    ) == [
        ("F205a7bc5959da184", "USD", 1264069778),
        ("F7dbaecc4b27add9c", "AUD", 1585333592),
        ("Fac171e23be6dcda6", "USD", 5358557005),
    ]
    name = "PrairieStone Labs 3F73EB Ltd"
    rows, _, _ = await read(
        c, "protection", subjects=[await party(name)], subject_scope="provider"
    )
    assert rows and all(r["provider"] == name for r in rows)
    assert any(
        r["borrowers"] == "MapleDelta Labs 796C0C Ltd"
        and r["contractual_minor"] == 1882989748
        and r["recognized_minor"] == 0
        and r["currency"] == "CHF"
        for r in rows
    )
    print("Selected borrower and guarantor passed", flush=True)


async def check(c):
    rows, _, _ = await read(c, "protection")
    known = [r for r in rows if r["recognized_minor"] is not None]
    assert known and any(
        r["recognized_minor"] > 0 and r["security_minor"] > 0 for r in known
    )
    for r in known:
        assert (
            0 <= r["recognized_minor"] <= r["contractual_minor"] <= r["remaining_minor"]
        )
        assert (
            0
            <= r["residual_minor"]
            == r["covered_minor"] - r["security_minor"] - r["recognized_minor"]
        )
    corrected, _, _ = await read(c, "protection", known_at="2026-01-02")
    before = {r["agreement"]: r["provider"] for r in rows}
    assert any(before[r["agreement"]] != r["provider"] for r in corrected)
    rows, _, _ = await read(c, "group_decisions")
    assert {"review", "within limit", "breach"} <= {r["status"] for r in rows}
    print(
        "Distinct limits",
        len({r["cap_minor"] for r in rows}),
        "changed membership effects",
        sum(bool(r["membership_effect_minor"]) for r in rows),
        flush=True,
    )
    crossings = [
        r
        for r in rows
        if r["prior_members_minor"] is not None
        and r["observed_minor"] is not None
        and r["prior_members_minor"] <= r["cap_minor"] < r["observed_minor"]
    ]
    assert crossings
    print("Membership crossings", len(crossings), crossings[0], flush=True)
    assert len({r["cap_minor"] for r in rows}) > 5
    assert any(r["parent_limit"] for r in rows)
    for r in rows:
        if r["observed_minor"] is not None:
            assert r["excess_minor"] == max(0, r["observed_minor"] - r["cap_minor"])
    rows, _, _ = await read(c, "credit_obligations")
    assert len(rows) == len({r["obligation"] for r in rows})
    joint = next(r for r in rows if r["co_borrowers"] and r["status"] == "verified")
    print("Joint example", joint["company"], joint["co_borrowers"], flush=True)
    selected = [joint["party"]]
    for name in joint["co_borrowers"].split(", "):
        lookup = await c.call(
            "find",
            name=BANK,
            kind="parties",
            q=name,
            as_of="2025-12-31",
            offset=0,
        )
        selected.append(lookup["rows"][0]["id"])
    for scope in [selected[1:], selected]:
        a, _, _ = await read(c, "credit_obligations", subjects=scope)
        assert [r for r in a if r["obligation"] == joint["obligation"]] == [joint]
    rows, _, _ = await read(c, "facility_capacity")
    assert any(
        r["syndicated"]
        and r["bank_share_minor"] == (r["commitment_minor"] * 4 + 5) // 10
        for r in rows
    )
    for r in rows:
        if r["status"] == "verified":
            assert (
                r["available_minor"] - r["excess_minor"]
                == r["commitment_minor"] - r["drawn_minor"] - r["reserved_minor"]
            )
    rows, _, _ = await read(c, "counterparty_risk")
    assert any(
        r["trade_count"] > 1 and r["offset_minor"] and r["future_minor"] for r in rows
    )
    for r in rows:
        if r["netted_minor"] is not None:
            assert (
                r["positive_minor"] - r["offset_minor"]
                == r["netted_minor"]
                == max(r["signed_minor"], 0)
            )
    rows, _, _ = await read(c, "asset_claims")
    assert len(rows) == len({r["asset"] for r in rows})
    assert any(r["trading"] and r["allocated_minor"] is None for r in rows)
    assert all(
        r["allocated_minor"] is None or r["allocated_minor"] <= r["valuation_minor"]
        for r in rows
    )
    rows, _, _ = await read(c, "business_dependencies")
    assert any(r["common_control"] is False and r["connected"] for r in rows)
    rows, _, _ = await read(c, "guarantee_network")
    assert any(r["cycle"] for r in rows)
    assert any(
        r["country"] == "CA"
        and r["subsidiary"]
        and r["provider_id"] != r["borrower_id"]
        for r in rows
    )
    print("Expanded credit checks passed", flush=True)


if __name__ == "__main__":
    verify = {"worked": worked, "selected": selected_company, "credit": check}[
        sys.argv[1]
    ]
    for ch in ["REST", "MCP"]:
        c = Client("combined", channel=ch)
        asyncio.run(verify(c))
