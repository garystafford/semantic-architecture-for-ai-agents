"""Exercise scheduled events, delayed delivery and changing identities in the isolated fixture."""

import asyncio

from demo.analyst import Client
from harbor.contract import FIELDS, KEYS
from harbor.operational import checkpoint, clock, stamp

from .operating_example import revolver
from .operational_controls import local
from .progress import lock, tick
from .source_event import append, move
from .verify_operational import NAME, read, wait_for


def change(system, kind, key, event, hour, values, effective="2026-01-03", **kw):
    item = dict(
        source=system,
        change=kind,
        target=key,
        actor=system + "-operator",
        reason="Independent lifecycle controls",
        event=event,
        recorded=f"2026-01-03T{hour}:00:00Z",
        effective=effective,
        values=values,
        **kw,
    )
    if system == "risk":
        from .risk_proposal import submit

        submit(NAME, item | {"actor": "risk-proposer"})
    return append(NAME, item)


async def check():
    client = Client()
    parts = [
        ["lending", "FC", "repricing", "repricing"],
        ["risk", "L2", "approval", "approval"],
    ]
    source = revolver(0, 2, 1, "corporate")

    def batch(t, hour, **kw):
        entry = (
            dict(zip(FIELDS[t], source[t][0]))
            | kw
            | {
                "recorded": stamp(f"2026-01-03T{hour}:00:00Z"),
                "valid_from": "2026-01-03",
            }
        )
        return {
            "records": [{"table": t, "row": entry}],
            "expected": [[t] + [entry[k] for k in KEYS[t]]],
        }

    change(
        "lending",
        "batch",
        "FC",
        "repricing",
        "10",
        batch("lines", "10", spread_bp=165),
        participants=parts,
        operation="annual-renewal",
    )
    day = "2026-01-03"

    async def members(when, mode):
        return (
            await read(
                client,
                "groups",
                when,
                subjects=["D"],
                select={"members": "$members"},
                reporting=mode,
            )
        )[1]

    if clock()[:13] == day + "T10":
        await asyncio.sleep(3)
        out = await members(day, "current")
        assert out.get("error") == "pending cross-source operation", out
        await local(client, day, "current")
        print(
            "Incomplete loan amendment withheld while all five systems report healthy"
        )
    change(
        "risk",
        "batch",
        "L2",
        "approval",
        "11",
        batch("limits", "11", policy="L2", replaces="L1", cap=1800),
        participants=parts,
        operation="annual-renewal",
    )
    change(
        "kyc",
        "transfer",
        "EC",
        "scheduled",
        "12",
        {"holder": "B"},
        effective="2026-01-06",
        end="2026-01-08",
    )
    change(
        "kyc",
        "identity",
        "CC",
        "withdraw",
        "13",
        {"directory": "customers", "party": "", "candidates": ["C"]},
        effective="2026-01-04",
        end="2026-01-05",
    )
    change(
        "kyc",
        "identity",
        "CC",
        "restore",
        "14",
        {"directory": "customers", "party": "C", "candidates": []},
        effective="2026-01-06",
    )
    party = dict(zip(FIELDS["parties"], source["parties"][0]))
    for field in ("valid_from", "valid_until", "recorded"):
        party.pop(field)
    party.update(
        party="F",
        legal_name="Hawthorne Fasteners Ltd",
        registration="REG0025",
        tax_id="VAT0025",
        aliases="Hawthorne",
    )
    pos = change("kyc", "register", "F", "register", "15", party)
    await wait_for(pos)
    for count in range(20):
        if all(checkpoint(NAME, s)["pos"] >= 1 for s in ("lending", "risk")):
            break
        await asyncio.sleep(1)
    result = await client.call(
        "find", name=NAME, q="Fasteners", kind="parties", as_of=day
    )
    assert result["rows"][0]["id"] == "F", result
    print("New registration found in published directory")
    for day, expected in [
        ("2026-01-03", 2),
        ("2026-01-05", 2),
        ("2026-01-06", 1),
        ("2026-01-08", 1),
        ("2026-01-09", 2),
    ]:
        if clock()[:10] < day:
            with lock():
                move(day + "T19:00:00Z")
                tick()
        result = await members(
            day, "current" if day == clock()[:10] else "reconstructed"
        )
        assert result.get("rows") == [{"members": expected}], result
        print(day, expected, "members")
    for day, owner in [("2026-01-05", None), ("2026-01-06", "C")]:
        _, res = await read(
            client, "accounts", day, subjects=["ANorth"], select={"owner": "$owner"}
        )
        assert res.get("rows") == [{"owner": owner}], res
        print(day, "identity", owner)
    if clock()[:10] < "2026-01-31":
        with lock():
            move("2026-01-31T23:59:59Z")


if __name__ == "__main__":
    asyncio.run(check())
