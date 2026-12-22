"""Unscored local transport check. Actual live receipts are stored in private output."""

import asyncio
import os
import secrets
import sys

import httpx

from demo.analyst import SERVICE, Client, ask
from hc16.contract import canonical, digest, require
from hc16.native import root


async def check(mode):
    os.umask(0o077)
    folder = root() / ("validation-" + secrets.token_hex(4))
    folder.mkdir()
    print(folder)
    async with httpx.AsyncClient(trust_env=False) as http:
        print("ready", (await http.get(SERVICE + "/ready")).text)
    proofs = []
    for channel in ["REST", "MCP"]:
        client = Client("combined", channel=channel)
        try:
            cat = await client.call("discover")
            print(channel, cat.get("releases"), cat.get("error"))
            name = next(
                s for s in cat["releases"] if s.startswith(("h16canary", "h16corp"))
            )
            day = "2025-12-31"
            hits = await client.call(
                "find", name=name, kind="parties", q="", as_of=day, limit=4
            )
            key = hits["rows"][0]["id"]
            request = {
                "source": "groups",
                "release": name,
                "as_of": day,
                "subjects": [key],
                "interpretation": "Show this company’s ultimate group and its credit exposures.",
                "select": {
                    x: "$" + x
                    for x in [
                        "name",
                        "country",
                        "members",
                        "grade",
                        "grade_issue",
                        "known_usd",
                        "gross_usd",
                        "drawn_usd",
                        "undrawn_usd",
                    ]
                },
            }
            job = await client.call("query", plan=request, idempotency_key="smoke")
            print("job", job.get("state"), job.get("error"))
            out = await client.result(job["ticket"])
            print(
                "result",
                out.get("summary"),
                out.get("state"),
                out.get("error"),
                len(out.get("rows", [])),
            )
            require(out.get("rows"), "no group")
            proofs.append(digest(out["rows"]))
            assert (await client.call("query", plan=request, idempotency_key="smoke"))[
                "ticket"
            ] == job["ticket"]
            proof = await client.call("explain", ticket=job["ticket"])
            print("evidence", sorted(proof.get("support", {})))
            if mode == "model" and channel == "REST":
                answer, raw = await ask(
                    client,
                    "Which country is this company registered in and what is its principal activity? Show the company name too.",
                    name,
                    day,
                    [key],
                )
                (folder / "model.json").write_text(canonical(raw))
                print(
                    "planner",
                    answer.get("error"),
                    answer.get("plan", {}).get("source"),
                    answer.get("clarification"),
                )
                if answer.get("ticket"):
                    out = await client.result(answer["ticket"])
                    print(
                        "confirmed rows",
                        len(out.get("rows", [])),
                        list(out.get("rows", [{}])[0]),
                    )
        finally:
            (folder / (channel + ".json")).write_text(canonical(client.trace))
    require(len(set(proofs)) == 1, "transport discrepancy")


if __name__ == "__main__":
    asyncio.run(check(sys.argv[1]))
