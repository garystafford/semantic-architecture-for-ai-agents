"""Repeatable checks on the isolated revolver. No inference or warehouse calls."""

import asyncio
import secrets
import sys

from demo.analyst import Client
from harbor.contract import KEYS
from harbor.operational import checkpoint, clock, stamp
from scripts.source_event import append

NAME = "h16revolver"
CLOSE = "2025-12-31"
DAY = "2026-01-02"


def action(source, kind, key, event, hour, values, **changes):
    item = {
        "source": source,
        "change": kind,
        "target": key,
        "actor": source + "-operator",
        "reason": "Revolving line demonstration",
        "event": event,
        "recorded": f"{DAY}T{hour}:00:00Z",
        "effective": DAY,
        "values": values,
    } | changes
    return append(NAME, item)


def quote():
    when = stamp(DAY + "T08:00:00Z")
    record = {
        "currency": "USD",
        "quote": "USD",
        "valued": DAY,
        "rate_type": "close",
        "rate": 10000,
        "origin": "Treasury",
        "recorded": when,
    }
    expected = [["fx"] + [record[k] for k in KEYS["fx"]]]
    action(
        "trading",
        "batch",
        "treasury",
        "fx-1",
        "08",
        {"records": [{"table": "fx", "row": record}], "expected": expected},
    )


async def read(c, source="lines", day=CLOSE, **kw):
    fields = "facility root commitment_usd drawn_usd undrawn_usd"
    select = kw.pop("select", {k: "$" + k for k in fields.split()})
    plan = dict(
        source=source,
        as_of=day,
        release=kw.pop("release_override", NAME),
        select=select,
        interpretation="Trace a revolving line",
        **kw,
    )
    ticket = await c.call("query", plan=plan, idempotency_key=secrets.token_hex(16))
    assert "ticket" in ticket, ticket
    return ticket["ticket"], await c.result(ticket["ticket"])


def verify(out, owner, draw):
    assert "rows" in out, out
    (r,) = [r for r in out["rows"] if r["facility"] == "FC"]
    print(out["summary"]["reporting"], out["summary"]["cutoff"], r, flush=True)
    assert (r["root"], r["commitment_usd"], r["drawn_usd"], r["undrawn_usd"]) == (
        owner,
        3000000,
        draw,
        3000000 - draw,
    ), r


async def wait_for(pos):
    for _ in range(40):
        if checkpoint(NAME, "kyc")["pos"] >= pos:
            return
        await asyncio.sleep(0.5)
    raise AssertionError("worker publication pending")


async def check(step, channel):
    c = Client("combined", channel=channel)
    if step == "issue":
        t, result = await read(c)
        verify(result, "A", 2000000)
        documents = (await c.call("documents"))["documents"]
        if not documents:
            out = await c.call("issue", ticket=t)
            assert "document" in out, out
            print("Approved close archived")
    if step == "delay":
        quote()
        action("kyc", "transfer", "EC", "transfer-1", "09", {"holder": "D"})
        for attempt in range(2):
            action("core", "post", "ANorth", "payment-1", "10", {"delta": -10000000})
        _, result = await read(c, day=DAY, reporting="current")
        assert result.get("error") == "pending relationship publication", result
        print("Pending relationship blocks dependent result")
        _, entries = await read(
            c,
            "postings",
            DAY,
            reporting="current",
            subjects=["ANorth"],
            select={"delta": "$delta", "seq": "$seq"},
        )
        assert (
            "rows" in entries
            and sum(r["delta"] for r in entries["rows"]) == 110000000
            and len(entries["rows"]) == 4
        ), entries
        print("Local posting available and replay counted once")
    if step == "recover":
        await wait_for(1)
        if clock()[:13] == DAY + "T10":
            verify((await read(c, day=DAY, reporting="current"))[1], "D", 1900000)
        action(
            "core", "reverse", "ANorth", "reverse-1", "11", {"original": "payment-1"}
        )
        if clock()[:13] == DAY + "T11":
            verify((await read(c, day=DAY, reporting="current"))[1], "D", 2000000)
        pos = action(
            "kyc",
            "transfer",
            "EC",
            "correction-1",
            "12",
            {"holder": "D"},
            revision="transfer-1",
            replaces="transfer-1",
            recorded="2026-01-03T08:00:00Z",
            effective="2025-12-30",
        )
        await wait_for(pos)
    if step == "follow":
        parent, result = await read(c, day=DAY, cutoff=DAY + "T10:30:00Z")
        verify(result, "D", 1900000)
        _, follow = await read(c, day=DAY, parent_ticket=parent)
        verify(follow, "D", 1900000)
        assert follow["summary"]["cutoff"] == result["summary"]["cutoff"]
        print(channel, "Follow-up kept the pre-reversal cutoff")
    if step == "amendment":
        for time in ("10:30", "11:30"):
            day = "2026-01-03"
            _, result = await read(
                c,
                "groups",
                day,
                cutoff=day + "T" + time + ":00Z",
                subjects=["D"],
                select={"members": "$members"},
            )
            if time == "10:30":
                assert result.get("error") == "pending cross-source operation", result
            else:
                assert result["rows"] == [{"members": 2}], result
            print(channel, time, result.get("error", result.get("rows")))
    if step == "history":
        docs = await c.call("documents")
        doc = next(d for d in docs["documents"] if d["release"] == NAME)
        receipt = await c.call("issued", document=doc["document"])
        verify(await c.result(receipt["ticket"]), "A", 2000000)
        verify((await read(c))[1], "A", 2000000)
        verify(
            (await read(c, reporting="restated", known_at="2026-01-03"))[1],
            "D",
            2000000,
        )
        for time, owner, draw in [
            ("08:30", "A", 2000000),
            ("09:30", "D", 2000000),
            ("10:30", "D", 1900000),
            ("11:30", "D", 2000000),
        ]:
            verify(
                (await read(c, day=DAY, cutoff=DAY + "T" + time + ":00Z"))[1],
                owner,
                draw,
            )


if __name__ == "__main__":
    asyncio.run(check(*sys.argv[1:]))
