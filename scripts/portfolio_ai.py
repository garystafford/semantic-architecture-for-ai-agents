"""Submit original requests through the analyst host, via live REST and MCP."""

import asyncio
import json
import os
import re
import sys
import traceback
import uuid
from functools import lru_cache
from pathlib import Path

import httpx

from esi.integrity import sha
from harbor.native import root
from scripts.portfolio_cohorts import join
from scripts.portfolio_controls import BANK, BUNDLE, DAY, book
from scripts.portfolio_selection import examples
from scripts.portfolio_sol import validation
from scripts.portfolio_variants import anchor, inventory, variant


@lru_cache(None)
def population():
    rows, values = book()
    return join(rows), values


def live(k, q):
    d, values = population()
    # Resolve input identifiers exclusively on the test driver side.
    party = {r[4]: r[0] for r in d["parties"]}
    owner = {
        r[0]: party[r[3]]
        for t in ("borrowers", "customers", "subjects", "counterparties")
        for r in d[t]
    }
    acts = {r[0]: owner[r[1]] for r in d["accounts"] if r[6] <= q["day"] <= r[7]}
    lines = [owner[r[1]] for r in d["lines"] if r[8] <= q["day"] <= r[9]]
    idx = list(inventory()).index(k)
    parent = anchor(k)[0]
    sub = q["subject"]
    who = [parent[0]] if sub else []
    text = q["question"]
    if k.startswith(("F1.", "F2.", "P4.drill", "P4.navigation")):
        dec = [r for r in d["postings"] if r[0] in acts and r[2][:7] == "2025-12"]
        if "entry " in text:
            field = 9 if "counterparty" in text else 8
            entry = next(r for r in dec if bool(r[field]) == ("omitted" not in k))
            text = re.sub(
                r"entry \d+ of account L0",
                f"entry {entry[1]} of account {entry[0]}",
                text,
            )
        else:
            entry = dec[idx % len(dec)]
        who = [acts[entry[0]]]
    elif k.startswith(
        ("F3.", "F4.", "I4.", "F5.multiple", "F5.owner", "F5.branches", "F7.")
    ):
        who = [lines[idx % len(lines)]]
    elif k.startswith("F6."):
        trades = [r[0] for r in d["trades"] if r[5][:10] <= q["day"]]
        who = [trades[idx % len(trades)]]
    elif k.startswith("F8."):
        who = (
            [next(t for t, r in values.items() if r[5] < 0)]
            if k == "F8.breach"
            else [parent[0]]
        )
    elif k.startswith("G2.onboard"):
        who = [next(r[0] for r in d["parties"] if r[10] > DAY)]
    elif k.startswith("G1.") and sub == "A":
        who = [d["edges"][idx][2]]
    elif k == "I2.alias":
        text = text.replace("Harbor A", examples()[1])
    elif k == "I2.same_name":
        text = text.replace("Aurora", parent[2].split("|")[-1])
    for old, table in [
        (" BA", "borrowers"),
        (" BU", "borrowers"),
        (" id9", "customers"),
        (" id10", "customers"),
        (" SU", "subjects"),
    ]:
        if old in text:
            identifier = d[table][idx][0]
            if k.startswith("I1.unmatched"):
                active = {r[1] for r in d["sureties"] if r[6][:10] <= q["day"] <= r[5]}
                identifier = next(
                    r[0] for r in d[table] if (r[0] in active) == k.endswith("active")
                )
            text = text.replace(old, " " + identifier)
    picks, _ = examples()
    if k in picks:
        who = [picks[k]]
    return dict(q, release=BANK, question=text, subjects=who)


def boundary(k, q):
    name = variant(k, published=True)[0]
    sub = q["subject"]
    if sub == "P" and not k.startswith("R"):
        sub = anchor(k)[0][0]
    return dict(q, release=name, subjects=[sub] if sub else [])


def corporate_release(mode):
    if mode == "live":
        return BANK
    # The combined-role probe must stay inside the tested publication.
    path = root() / "bundles" / "credit2_boundary" / "manifest.json"
    releases = json.loads(path.read_text())["releases"]
    for name in (BANK, "h16v5port"):
        if releases.get(name, {}).get("domain") == "corporate":
            return name
    raise ValueError("Boundary publication lacks a corporate portfolio")


async def run(folder, mode, filters):
    os.umask(0o077)
    os.environ.update(
        HC16_VALIDATION="0",
    )
    meter = validation(folder)
    from demo.analyst import SERVICE, app_for

    folder.mkdir(parents=True)
    manifest = sha(
        root()
        / "bundles"
        / (BUNDLE if mode == "live" else "credit2_boundary")
        / "manifest.json"
    )
    api = "http://127.0.0.1:18991"

    def ready():
        if meter and meter.totals()["errors"]:
            raise RuntimeError("Unresolved hosted request, check the ledger")
        assert httpx.get(SERVICE + "/ready", timeout=45, trust_env=False).json() == {
            "ready": True,
            "manifest": manifest,
        }

    ready()
    clients = {}
    cases = inventory()

    async def one(k, q, ch):
        role = q["role"]
        if role not in clients:
            app = app_for(role, 18991, audit_path=folder / "host", meter=meter)
            clients[role] = httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url=api,
                headers={"origin": api},
                timeout=240,
            )
        session = str(uuid.uuid4())
        receipt = {
            "case": k,
            "channel": ch,
            "interaction": session,
            "manifest": manifest,
            "request": q,
        }

        async def send(op, **args):
            resp = await clients[role].post(
                "/call",
                json={"channel": ch, "session": session, "op": op, "args": args},
            )
            resp.raise_for_status()
            return resp.json()

        try:
            ask = await send(
                "ask",
                question=q["question"],
                day=q["day"],
                release=q["release"],
                subjects=q["subjects"],
            )
            receipt["ask"] = ask
            if "ticket" not in ask:
                return
            ticket = ask["ticket"]
            for _ in range(600):
                state = await send("status", ticket=ticket)
                if state.get("state") not in ("queued", "running"):
                    break
                await asyncio.sleep(0.25)
            receipt["state"] = state
            if state.get("state") != "completed":
                return
            rows = []
            cursor = ""
            while True:
                page = await send("page", ticket=ticket, cursor=cursor)
                assert page["offset"] == len(rows)
                rows.extend(page["rows"])
                cursor = page.get("next")
                if not cursor:
                    break
            assert len(rows) == page["total"]
            receipt.update(rows=rows, summary=page["summary"])
            for op in q["ops"]:
                if op == "other_population":
                    receipt[op] = await send(
                        "find",
                        name=corporate_release(mode),
                        kind="parties",
                        q="",
                        as_of=DAY,
                    )
                elif op == "explain":
                    receipt[op] = await send(op, ticket=ticket, index=0)
                elif op in ("assess", "scenario", "decision_denied"):
                    receipt[op] = await send(
                        "assess" if op == "decision_denied" else op,
                        ticket=ticket,
                        index=0,
                        reduce_undrawn_pct=10,
                    )
                else:
                    raise ValueError(op)
        except (
            Exception
        ):  # noqa: BLE001 - preserve the failed receipt and continue the inventory
            receipt["failure"] = traceback.format_exc()
        finally:
            path = folder / f"{k}.{ch}.json"
            with path.open("x") as f:
                json.dump(receipt, f)
            print(
                k,
                ch,
                (
                    (
                        receipt.get("ask", {}).get("plan", {}).get("source"),
                        len(receipt["rows"]),
                    )
                    if "rows" in receipt
                    else str(
                        receipt.get("failure")
                        or receipt.get("state")
                        or receipt.get("ask")
                    )[:140]
                ),
                flush=True,
            )

    for k, v in cases.items():
        if v.get("blocked") or (mode == "live" and k.startswith("R")):
            continue
        if filters and not any(
            k == x or k + ".REST" == x or k + ".MCP" == x or k.startswith(x + ".")
            for x in filters
        ):
            continue
        q = (live if mode == "live" else boundary)(k, v)
        work = []
        for ch in ("REST", "MCP"):
            if (
                filters
                and k + "." + ("MCP" if ch == "REST" else "REST") in filters
                and k + "." + ch not in filters
            ):
                continue
            work.append(one(k, q, ch))
        await asyncio.gather(*work)
        ready()
    for c in clients.values():
        await c.aclose()


if __name__ == "__main__":
    asyncio.run(run(Path(sys.argv[1]), sys.argv[2], sys.argv[3:]))
