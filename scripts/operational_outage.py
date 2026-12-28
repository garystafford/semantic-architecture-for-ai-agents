"""Withhold an instruction in the isolated test copy and confirm scoped denial and recovery."""

import asyncio
import sys
from pathlib import Path

from demo.analyst import Client
from harbor.native import root
from harbor.operational import clock

from .operational_controls import local
from .progress import profile
from .verify_operational import CLOSE, NAME, read


async def run(phase, item=None):
    assert NAME in profile() and root().resolve().is_relative_to(Path.cwd() / "output")
    c = Client()
    if phase == "signals":
        return await check_signals(c)
    if phase == "restored":
        _, out = await read(
            c, "groups", CLOSE, select={"name": "$name", "gross": "$gross_usd"}
        )
        assert len(out.get("rows", [])) == 2, out
        print("Historical groups restored")
        return

    # Only these two fixtures in the isolated example can be withheld.
    path = (
        root()
        / {
            "receipt": f"receipts/{NAME}/trading/1",
            "register": f"register/{NAME}/0/marks.gz",
        }[item]
    )
    saved = path.with_suffix(".hold")
    if phase == "hide":
        if saved.exists():
            raise RuntimeError("restore pending")
        path.rename(saved)
    elif phase == "restore":
        if path.exists():
            raise RuntimeError("refusing to replace a new file")
        saved.rename(path)
    elif phase == "held":
        day = clock()[:10]
        _, out = await read(
            c,
            "groups",
            day,
            select={"name": "$name", "gross": "$gross_usd"},
            reporting="current",
        )
        assert out.get("state") == "failed" and "rows" not in out, out
        print(path.name, "withheld", out["error"])
        await local(c, day, "current")
    else:
        raise ValueError(phase)


async def check_signals(c):
    from .progress import pulse

    # A live source may be behind, even with no gap in the delivery sequence.
    coverage = root() / "receipts" / NAME / "trading/complete-through"
    assert not coverage.exists()
    day = clock()[:10]
    try:
        coverage.write_text("2026-01-30T23:59:59Z")
        pulse(NAME, "trading")
        await asyncio.sleep(0.4)
        _, held = await read(
            c, "groups", day, reporting="current", select={"gross": "$gross_usd"}
        )
        assert held.get("error") == "waiting for trading progress", held
        print("Healthy Trading connection, late close withheld")
        await local(c, day, "current")
    finally:
        coverage.unlink(missing_ok=True)
        pulse(NAME, "trading")
    # The issuing system has no January 2 observation for this active trade.
    _, missing = await read(
        c, "groups", "2026-01-02", subjects=["A"], select={"gross": "$gross_usd"}
    )
    assert missing.get("rows") == [{"gross": None}], missing
    print("Absent January 2 valuation", missing.get("error", missing.get("rows")))


if __name__ == "__main__":
    asyncio.run(run(*sys.argv[1:]))
