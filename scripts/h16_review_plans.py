"""Separate semantic checks of independent questions. Do not credit the natural-language planner."""

import asyncio
import json
import os
import secrets
import sys
from math import isclose

from demo.analyst import Client
from hc16.contract import canonical, require
from hc16.native import root


async def check(folder):
    os.umask(0o077)
    path = root() / folder
    expected = json.loads((path / "expected.json").read_text())
    c = Client("combined")
    cat = await c.call("discover")
    name = next(n for n, d in cat["populations"].items() if d == "corporate")
    a, b = expected["q1"], expected["q2"]
    trace = path / ("plans-" + secrets.token_hex(4) + ".json")

    async def question(key, t, select, previous=None, **kw):
        p = {
            "release": name,
            "as_of": "2025-12-31",
            "subjects": [key],
            "interpretation": "Independent direct plan verification",
            "source": t,
            "select": select,
            "parent_ticket": previous,
            **kw,
        }
        response = await c.call("query", plan=p, idempotency_key=secrets.token_hex(10))
        require("ticket" in response, str(response))
        ticket = response["ticket"]
        answer = await c.result(ticket)
        require(
            answer.get("total") == 1, answer.get("error") or "unexpected cardinality"
        )
        return ticket, answer["rows"][0]

    ratio = [
        "mul",
        100,
        ["div", ["sub", "$gross_usd", ["mul", 0.5, "$undrawn_usd"]], "$gross_usd"],
    ]
    sel = {
        **{k: "$" + k + "_usd" for k in ("gross", "drawn", "undrawn")},
        "percentage": ratio,
    }
    try:
        for channel in ["REST", "MCP"]:
            c.channel = channel
            ticket, x = await question(a["party"], "groups", sel)
            assert all(
                x[k] == a["scope"][k] for k in ("gross", "drawn", "undrawn")
            ) and isclose(x["percentage"], a["ratio"])
            _, y = await question(
                a["party"],
                "parties",
                {
                    **sel,
                    "change": [
                        "sub",
                        ratio,
                        [
                            "first",
                            "group",
                            "g",
                            [
                                "mul",
                                100,
                                [
                                    "div",
                                    [
                                        "sub",
                                        "$g.gross_usd",
                                        ["mul", 0.5, "$g.undrawn_usd"],
                                    ],
                                    "$g.gross_usd",
                                ],
                            ],
                        ],
                    ],
                },
                ticket,
            )
            assert all(
                y[k] == a["own"][k] for k in ("gross", "drawn", "undrawn")
            ) and isclose(y["change"], a["delta"])
            print("PASS", channel, "formula and point difference")
            kw = {"where": ["eq", "$currency", b["currency"]], "since": "2025-12-01"}
            sel2 = {
                "positive": "$inflow_minor",
                "negative": ["mul", -1, "$outflow_minor"],
                "count": "$entry_count",
                "net": "$movement_minor",
            }
            ticket, x = await question(b["party"], "movements", sel2, **kw)
            assert all(x[k] == b[k] for k in sel2)
            _, y = await question(
                b["party"],
                "movements",
                {
                    **sel2,
                    "group_net": "$group_movement_minor",
                    "signed": ["min", "postings", "p", "$p.delta"],
                    "dates": ["argmin", "postings", "p", "$p.delta", "$p.booked"],
                },
                ticket,
                **kw,
            )
            assert y["group_net"] == b["group_net"] and sorted(
                (k, y["signed"]) for k in y["dates"]
            ) == sorted(tuple(p) for p in b["ties"])
            print("PASS", channel, "bookings, group comparison and all tied dates")
    finally:
        trace.write_text(canonical(c.trace))


if __name__ == "__main__":
    asyncio.run(check(sys.argv[1]))
