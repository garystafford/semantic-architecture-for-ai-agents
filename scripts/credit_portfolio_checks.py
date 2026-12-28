"""Reconcile the live 2.0 portfolio against separately regenerated origination records."""

import asyncio
import json
import os
import sys
from collections import Counter
from pathlib import Path

from demo.analyst import Client
from harbor.contract import MONTHS
from scripts.credit_bank import originate, rates
from scripts.credit_checks import read
from scripts.lending_cycle import CLOSE, COLUMNS, INPUTS, originations

DAY = "2025-12-31"
SEED = 1616
FIELDS = [
    "party",
    "name",
    "members",
    "gross_usd",
    "drawn_usd",
    "undrawn_usd",
    "limit_usd",
    "headroom_usd",
    "grade",
]


def expected(rows, day, *, with_cycle=False):
    """Independently roll up signed source amounts, without the service or graph."""
    fx = {c: rate for c, _, d, _, rate, *_ in rates(SEED) if d == day}

    def dollars(n, c):
        return (n * fx[c] + 500_000) // 1_000_000

    parents = {
        e[2]: e[1]
        for e in rows["edges"]
        if e[3] == "control" and e[5] <= day <= e[6] and not e[8] and e[7][:10] <= day
    }

    def root(k):
        seen = set()
        while k in parents:
            assert k not in seen
            seen.add(k)
            k = parents[k]
        return k

    registered = {r[4]: r[0] for r in rows["parties"] if r[10] <= day <= r[11]}
    owners = {
        r[0]: registered[r[3]]
        for t in ("subjects", "borrowers", "counterparties")
        for r in rows[t]
        if r[3] in registered
    }
    members = Counter(root(k) for k in registered.values())
    values = Counter()
    funded = Counter()
    commitments = Counter()
    bridge = {r[0]: r[2] for r in rows["accounts"]}
    balance = Counter()
    for account, close, value, *_ in rows["statements"]:
        if close == day:
            balance[bridge[account]] += value
    for _, b, link, _, currency, value, _, _, lo, hi, _ in rows["lines"]:
        if lo <= day <= hi:
            k = root(owners[b])
            commitments[k] += dollars(value, currency)
            funded[k] += dollars(balance[link], currency)
            values[k] += dollars(value, currency)
    if with_cycle and day == CLOSE:
        inputs = {
            t: [dict(zip(COLUMNS[t], r, strict=True)) for r in rows[t]] for t in INPUTS
        }
        for loan in originations(inputs, SEED):
            owner = root(owners[loan["borrower"]])
            amount = dollars(loan["committed"], loan["currency"])
            values[owner] += amount
            commitments[owner] += amount
            funded[owner] += dollars(loan["draw"], loan["currency"])
    for _, b, c, value, _, hi, stamp in rows["sureties"]:
        if stamp[:10] <= day <= hi:
            values[root(owners[b])] += dollars(value, c)
    trades = {r[0]: r[1] for r in rows["trades"]}
    for trade, close, c, value, _ in rows["marks"]:
        if close == day:
            values[root(owners[trades[trade]])] += dollars(value, c)
    policies = [
        r
        for r in rows["limits"]
        if r[2] == "group" and r[8] <= day <= r[9] and r[10][:10] <= day
    ]
    superseded = {r[11] for r in policies}
    limits = {owners[r[1]]: r[4] for r in policies if r[0] not in superseded}
    assert not (set(values) - set(members))
    return {
        k: (
            members[k],
            values[k],
            funded[k],
            commitments[k] - funded[k],
            limits[k],
            limits[k] - values[k],
        )
        for k in members
    }


async def run(out, days):
    out.mkdir(parents=True, exist_ok=False)
    source = [originate(i, 125, SEED, "corporate") for i in (0, 125)]

    async def reconcile(day, channel, reference):
        client = Client("combined", channel=channel)
        rows, ticket, summary = await read(
            client, "groups", day=day, select={f: "$" + f for f in FIELDS}
        )
        assert set(summary["sources"]) == {
            "core",
            "kyc",
            "lending",
            "risk",
            "trading",
            "Fuseki",
        }
        assert summary["completion"] == "verified"
        observed = {r["party"]: tuple(r[key] for key in FIELDS[2:-1]) for r in rows}
        assert len(rows) == len(reference) == len(observed)
        assert observed == reference, [
            (k, v, observed.get(k))
            for k, v in reference.items()
            if observed.get(k) != v
        ][:4]
        total = await client.call(
            "total", ticket=ticket, scope="all", field="gross_usd"
        )
        assert total["value"] == sum(v[1] for v in reference.values())
        breaches = [r for r in rows if r["headroom_usd"] < 0]
        rated = [r for r in rows if r["grade"]]
        result = {
            "day": day,
            "channel": channel,
            "groups": len(rows),
            "over": len(breaches),
            "gross": total["value"],
            "rated": len(rated),
            "investment_grade": sum(
                r["gross_usd"] for r in rated if r["grade"] in ("BBB", "BBB+", "A")
            )
            / sum(r["gross_usd"] for r in rated),
            "drawn_share": sum(v[2] for v in reference.values())
            / sum(v[2] + v[3] for v in reference.values()),
        }
        if day == DAY:
            assert 0 < len(breaches) < len(rows) * 0.05
            assert 0.50 < result["investment_grade"] < 0.85
            assert 0.30 < result["drawn_share"] < 0.70
        print(json.dumps(result), flush=True)
        (out / f"{day}-{channel}.json").write_text(
            json.dumps({"stats": result, "summary": summary, "rows": rows}, indent=2)
        )
        return observed

    for day in days:
        operational = os.environ.get("HARBOR_OPERATIONAL") == "1"
        reference = expected(source[0], day, with_cycle=operational) | expected(
            source[1], day, with_cycle=operational
        )
        a, b = await asyncio.gather(
            *(reconcile(day, c, reference) for c in ("REST", "MCP"))
        )
        assert a == b


if __name__ == "__main__":
    asyncio.run(
        run(Path(sys.argv[1]), sys.argv[2:] or [DAY] + [d for d in MONTHS if d != DAY])
    )
