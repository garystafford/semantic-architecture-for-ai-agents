"""Carry all previous Sol usage, including the interrupted conversation, into the cap."""

import json
from pathlib import Path
from sol_native.contract import ROOT, Halt, filehash, digest
from sol_native.run import recover, DEMO
from sol_native.billing import micro_usd

OLD = ROOT / "output/native/meridian-sol-001/live"


def read(path):
    return json.loads(path.read_text())


def price(u):
    i, c, w, o = u["inputs"], u["cached"], u["cache_write_tokens"], u["outputs"]
    if w is None:
        w = i - c
    if not (0 <= c <= i and 0 <= w <= i - c and o >= 0):
        raise Halt("unknown pricing")
    return ((i - c - w) * 2 + c * 0.1 + w * 2.5) * (2 if i > 272000 else 1) + o * (
        15 if i > 272000 else 10
    )


def tally(folder, idx):
    arm = "ABE"[idx]
    path = folder / f"{idx:04}.jsonl"
    ev = recover(path)
    if ev[0]["mode"] != "live" or ev[0]["arm"] != arm or ev[0]["question"] != DEMO:
        raise Halt("mismatch")
    wire = [
        json.loads(line) for line in (folder / (arm + ".wire")).read_text().splitlines()
    ]
    usage = [v for v in ev if v["event"] == "usage"]
    if len(wire) != len(usage) or len(wire) != sum(v["event"] == "request" for v in ev):
        raise Halt("outstanding usage")
    for r, u in zip(wire, usage):
        if not (
            r["model"] == u["model"] == "gpt-6.2-sol"
            and r["reasoning"]["effort"] == u["effort"] == "medium"
            and not r["output_limit_present"]
            and u["tier"] == "default"
        ):
            raise Halt("wire drift")
    return dict(
        arm=arm,
        trace=filehash(path),
        reason=ev[-1]["reason"],
        requests=len(usage),
        upper=sum(micro_usd(v["inputs"], v["outputs"]) for v in usage),
        estimated=sum(map(price, usage)) / 1e6,
        **{
            k: sum(v[k] or 0 for v in usage)
            for k in ("inputs", "cached", "cache_write_tokens", "outputs", "reasoning")
        },
    )


def prior():
    if (
        digest(read(OLD / "freeze.json")["manifest"])
        != "7ac8c4614d180514056a2c545fc2899789edb8a0bb21f26ce12842e5f10d4f8d"
    ):
        raise Halt("old manifest")
    record = read(OLD / "ledger.json")
    rows = [tally(OLD, i) for i in (0, 1)]
    if (
        len(list(OLD.glob("*.jsonl"))) != 2
        or record["reserved_micro_usd"]
        or sum(x["upper"] for x in rows) != record["upper_bound_micro_usd"]
        or record["upper_bound_micro_usd"] != 1267642.5
    ):
        raise Halt("previous usage")
    if read(OLD / "end.json")["sources"] != read(OLD / "start.json")["sources"]:
        raise Halt("previous data")
    return rows
