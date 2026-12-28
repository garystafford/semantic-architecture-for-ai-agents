"""Adversarial operational acceptance checks in the isolated bank."""

import asyncio
import hashlib
import json
import os
import sys

from demo.analyst import Client
from harbor.native import Reader, root
from harbor.operational import SYSTEMS

from .verify_operational import CLOSE, NAME, action, check, read, wait_for


def check_privileges():
    for s in SYSTEMS:
        with Reader(NAME).open({s}, "notice") as db:
            table = db.prefix + "journal"
            try:
                if s == "kyc":
                    db.kyc[table].find_one()
                elif s == "trading":
                    db.trades.query(f"select payload from {table}")
                else:
                    with db.sql[s].cursor() as cur:
                        cur.execute(f"select payload from {table}")
            except (
                Exception
            ) as exc:  # noqa: BLE001 - assert the driver-specific denial below
                assert any(
                    s in str(exc).lower()
                    for s in [
                        "permission",
                        "denied",
                        "authorized",
                        "privilege",
                        "grant",
                        "rights",
                    ]
                ), type(exc)
            else:
                raise AssertionError("excessive access " + s)
            print(s, "notice reader denied private payload")


def suspend(path, who):
    marker = path.parent / "suspended" / who
    marker.touch(mode=0o600, exist_ok=False)
    return marker


async def pages():
    token = (root() / "secrets/login-credit.analyst").read_text().strip()
    c = Client(bearer=token)
    who = hashlib.sha256(token.encode()).hexdigest()
    t, d = await read(
        c,
        source="parties",
        release_override="h16v5port2",
        select={"p": "$party"},
        measures={"count": ["count"]},
    )
    assert "rows" in d, d
    refs = []
    off = 0
    while off is not None:
        x = await c.call("explain", ticket=t, evidence_offset=off)
        assert "lineage" in x, x
        refs.extend(map(str, x["lineage"]))
        off = x["next_evidence_offset"]
    assert len(set(refs)) == len(refs) == d["rows"][0]["count"] > 100
    print("Reached all", len(refs), "distinct contributions")
    path = root() / "access/permissions.json"
    acl = json.loads(path.read_text())
    assert who not in acl["revoked"]
    marker = suspend(path, who)
    try:
        await asyncio.sleep(0.4)
        denied = await c.call("explain", ticket=t, evidence_offset=100)
        assert denied.get("error") == "Access denied", denied
        print("Revoked between evidence pages")
    finally:
        marker.unlink()


async def revoke_during_report():
    import secrets

    token = (root() / "secrets/login-credit.analyst").read_text().strip()
    who = hashlib.sha256(token.encode()).hexdigest()
    client = Client(bearer=token)
    path = root() / "access/permissions.json"
    acl = json.loads(path.read_text())
    assert who not in acl["revoked"]
    receipt = await client.call(
        "query",
        plan={
            "source": "groups",
            "release": os.environ["HARBOR_PORTFOLIOS"],
            "select": {"exposure": "$gross_usd"},
            "as_of": CLOSE,
            "interpretation": "Access check",
        },
        idempotency_key=secrets.token_hex(12),
    )
    ticket = receipt["ticket"]
    for _ in range(300):
        state = await client.call("status", ticket=ticket)
        if state["state"] != "queued":
            break
        await asyncio.sleep(0.2)
    assert state["state"] == "running", state
    marker = suspend(path, who)
    try:
        await asyncio.sleep(0.5)
        denied = await client.call("page", ticket=ticket)
        assert denied.get("error") == "Access denied", denied
        print("Active report access denied")
        await asyncio.sleep(15)
    finally:
        marker.unlink()
    await asyncio.sleep(0.6)
    final = await client.call("status", ticket=ticket)
    assert (
        final.get("state") == "failed" and final.get("error") == "access changed"
    ), final
    print("Interrupted report did not become readable after reauthorization")


async def local(c, day, mode):
    _, out = await read(
        c,
        "accounts",
        day,
        select={"value": "$balance", "account": "$account"},
        subjects=["ANorth"],
        reporting=mode,
    )
    assert out.get("rows") == [{"value": 120000000, "account": "ANorth"}] and out[
        "summary"
    ]["sources"] == ["core"], out
    print("Reconciled Core-only account 120000000 cents", day)


async def delay():
    c = Client()
    action(
        "kyc",
        "rename",
        "C",
        "rename-1",
        "09",
        {"legal_name": "Bennett Components Inc"},
        recorded="2026-01-03T09:00:00Z",
        effective="2026-01-03",
    )
    for key in ("A", "D"):
        _, out = await read(
            c,
            "groups",
            "2026-01-03",
            subjects=[key],
            select={"name": "$name", "members": "$members"},
            reporting="current",
        )
        assert out.get("error") == "pending relationship publication", out
    print("Both groups held while worker stopped")
    await local(c, "2026-01-03", "current")
    await local(c, CLOSE, "reconstructed")


async def directory(c):
    await wait_for(3)
    res = await c.call(
        "find", name=NAME, q="Bennett Components", kind="parties", as_of="2026-01-03"
    )
    assert res.get("rows") and res["rows"][0]["id"] == "C", res
    old = await c.call(
        "find", name=NAME, q="Alba Components", kind="parties", as_of=CLOSE
    )
    assert old["rows"][0]["id"] == "C"
    print(c.channel, "current and historical names resolve to C")
    _, out = await read(
        c,
        "groups",
        "2026-01-03",
        subjects=["D"],
        select={"name": "$name", "members": "$members"},
        reporting="current",
    )
    assert out.get("rows") and out["rows"][0]["members"] == 2, out
    print("Bennett group has two entities after transfer")


async def main(mode):
    if mode in ("revoke", "online"):
        await revoke_during_report()
    if mode == "offline":
        await delay()
    if mode == "online":
        check_privileges()
        for channel in ["REST", "MCP"]:
            await directory(Client(channel=channel))
            await check("history", channel)
        await pages()


if __name__ == "__main__":
    os.umask(0o077)
    asyncio.run(main(sys.argv[1]))
