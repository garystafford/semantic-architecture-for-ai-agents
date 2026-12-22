"""Unscored end-to-end lifecycle checks on the separate policy population."""

import asyncio
import os
import secrets
import subprocess
import sys

from demo.analyst import SERVICE, Client
from hc16.contract import canonical, require
from hc16.native import Reader, root


async def job(client, p, nonce=None):
    out = await client.call(
        "query", plan=p, idempotency_key=nonce or secrets.token_hex(8)
    )
    require("ticket" in out, str(out)[:80])
    return out["ticket"]


async def wait(client, ticket):
    while True:
        state = await client.call("status", ticket=ticket)
        if state["state"] == "completed":
            return
        require(state["state"] in ("running", "queued"), str(state))
        await asyncio.sleep(0.25)


async def main(release):
    os.umask(0o077)
    require(SERVICE.endswith(":8097"), "policy fixture only")
    folder = root() / ("policy-" + secrets.token_hex(4))
    folder.mkdir()
    print(folder)
    with Reader(release).open({"kyc"}) as reader:
        parties = reader.read_part(0, ["parties"])["parties"]
        expected = sorted(p["party"] for p in parties)
        require(
            len(expected) == 23
            and sum(p["jurisdiction"] == "DE" for p in parties) == 5
            and sum(p["jurisdiction"] in ("DE", "IT") for p in parties) == 6,
            "population",
        )
    clients = []

    def bind(role, channel="REST", session=None):
        clients.append(Client(role, session, channel))
        return clients[-1]

    a = bind("analyst")
    b = bind("analyst", "MCP", a.headers["X-Interaction"])
    c = bind("aggregate")
    d = bind("aggregate2", "MCP")
    base = {
        "source": "groups",
        "as_of": "2025-12-31",
        "release": release,
        "interpretation": "Policy controls",
    }
    p = {
        **base,
        "select": {"id": "$party", "gross": "$gross_usd", "members": "$members"},
        "order": ["members"],
    }
    try:
        t = await job(a, p, "reuse")
        assert await job(b, p, "reuse") == t
        assert "error" in await b.call(
            "query", plan=dict(p, where=False), idempotency_key="reuse"
        )
        await wait(b, t)
        one = await b.call("page", ticket=t)
        assert one["total"] == 23
        two = await a.call("page", ticket=t, cursor=one["next"])
        three = await b.call("page", ticket=t, cursor=two["next"])
        assert [len(pg["rows"]) for pg in [one, two, three]] == [
            10,
            10,
            3,
        ] and not three["next"]
        allrows = one["rows"] + two["rows"] + three["rows"]
        assert [r["id"] for r in allrows] == expected and all(
            r["members"] == 1 and r["gross"] > 0 for r in allrows
        )
        for scope, rows in [("all", allrows), ("page", two["rows"])]:
            denied = await bind("analyst").call("page", ticket=t)
            assert "error" in denied
            assert (
                await a.call(
                    "total", ticket=t, scope=scope, field="gross", cursor=one["next"]
                )
            )["value"] == sum(r["gross"] for r in rows)
        assert "error" in await b.call("page", ticket=t, cursor=one["next"] + "x")
        assert "error" in await c.call("page", ticket=t)
        print(
            "PASS 23 verified keys, 10/10/3, full and page sums, idempotency and invalid handles"
        )
        for x in [c, d]:
            assert "error" in await x.call(
                "find", name=release, kind="parties", q="", as_of=base["as_of"]
            )
            assert "error" in await x.call(
                "query", plan=p, idempotency_key="disallowed"
            )

        async def stage(x, col, val):
            arg = {
                **base,
                "where": ["eq", "$" + col, val],
                "select": {"gross": "$gross_usd"},
                "measures": {"gross": ["sum", "gross"]},
            }
            key = await job(x, arg)
            await wait(x, key)
            return key

        small = await stage(c, "activity", "28")
        assert "error" in await c.call("page", ticket=small)
        five = await stage(c, "country", "DE")
        six = await stage(d, "region", "150")

        async def expose():
            return await asyncio.gather(
                c.call("page", ticket=five), d.call("page", ticket=six)
            )

        out = await expose()
        assert sum("rows" in r for r in out) == 1 and sorted(
            "error" in r for r in out
        ) == [False, True]
        assert out == await expose()
        print("PASS suppression, concurrent REST and MCP, replay")
        limited = bind("scenario", "MCP")
        ticket = await job(limited, p)
        await wait(limited, ticket)
        assert "hypothetical_usd" in await limited.call(
            "scenario", ticket=ticket, reduce_undrawn_pct=10
        )
        assert "error" in await limited.call("assess", ticket=ticket)
        assert "error" in await limited.call(
            "query",
            plan=dict(p, select={"formula": ["sub", "$limit_usd", 1]}),
            idempotency_key="masked",
        )
        print("PASS restricted scenarios and denied decisions")
        require(os.getenv("HC16_VALIDATION") == "1", "isolated role controls only")

        def change(action, *args):
            subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "scripts.h16_access",
                    action,
                    "relationship",
                    *args,
                ],
                check=True,
            )

        change("restore")
        change("scope", "--release", release, expected[0])
        scoped = bind("relationship", "MCP")
        companion = bind("relationship", "REST", scoped.headers["X-Interaction"])
        allowed = {
            **base,
            "subjects": [expected[0]],
            "select": {"id": "$party", "gross": "$gross_usd"},
        }
        try:
            st = await job(scoped, allowed)
            await wait(companion, st)
            page = await scoped.call("page", ticket=st)
            assert page["rows"][0]["id"] == expected[0]
            assert "error" in await companion.call(
                "query",
                plan={**allowed, "subjects": [expected[1]]},
                idempotency_key="other",
            )
            assert "error" in await companion.call("explain", ticket=st)
            change("revoke")
            assert "error" in await companion.call("page", ticket=st)
            assert "error" in await companion.call("status", ticket=st)
            change("restore")
            assert "error" in await scoped.call("page", ticket=st)
            print(
                "PASS group-only grant, denied evidence, revocation, expired handle after restore"
            )
        finally:
            change("revoke")
    finally:
        (folder / "traces.json").write_text(canonical([c.trace for c in clients]))


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1]))
