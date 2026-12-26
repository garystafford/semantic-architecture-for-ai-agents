"""One-shot hosted validation instrument, accessible only to the local test browser."""

import asyncio
import contextvars
import json
import os
import re
import sqlite3
import sys
import time
from contextlib import closing

from fastapi.responses import JSONResponse

from hc16.contract import canonical, require
from scripts.h16_half_data import HOME

MODEL = "gpt-6.2-sol"
EFFORT = "medium"
CAP = 5_000_000_000
MAX_OUT = 1200
# Integer nanodollars per token, Standard short-context. Reserve the full short window.
INPUT, CACHED, OUTPUT = 2000, 100, 10000
RESERVE = 272000 * INPUT + MAX_OUT * OUTPUT
ROLES = ["analyst", "retail", "combined", "aggregate", "aggregate2", "scenario"]
current = contextvars.ContextVar("binding")
STOP = HOME / "HALT"


class Meter:
    def __init__(self, path):
        self.path = path
        with closing(self.db()) as c:
            c.execute("""CREATE TABLE IF NOT EXISTS calls(
            id INTEGER PRIMARY KEY, tag TEXT, stage TEXT, reserved INTEGER, estimated INTEGER,
            inputs INTEGER,cached INTEGER,outputs INTEGER,reasoning INTEGER, model TEXT, effort TEXT, stamp REAL)""")
            c.execute(
                "CREATE TABLE IF NOT EXISTS claims(tag TEXT PRIMARY KEY, session TEXT)"
            )

    def db(self):
        return sqlite3.connect(self.path, timeout=30, isolation_level=None)

    def claim(self, tag, session):
        with closing(self.db()) as c:
            c.execute("INSERT INTO claims VALUES (?,?)", (tag, session))

    def reserve(self, tag):
        with closing(self.db()) as c:
            c.execute("BEGIN IMMEDIATE")
            used = c.execute("SELECT coalesce(sum(reserved),0) FROM calls").fetchone()[
                0
            ]
            if (
                used + RESERVE > CAP
                and c.execute("SELECT 1 FROM calls WHERE stage='reserved'").fetchone()
            ):
                return None
            require(used + RESERVE <= CAP, "reservation would exceed authorization")
            require(
                c.execute("SELECT count(*) FROM calls WHERE tag=?", (tag,)).fetchone()[
                    0
                ]
                < 5,
                "call limit",
            )
            ident = c.execute(
                "INSERT INTO calls(tag,stage,reserved,stamp) VALUES (?,?,?,?)",
                (tag, "reserved", RESERVE, time.time()),
            ).lastrowid
            c.commit()
            return ident

    def settle(self, i, n, cached, out, reason, model, status):
        require(
            0 <= cached <= n <= 272000 and 0 <= reason <= out <= MAX_OUT, "usage bounds"
        )
        cost = INPUT * (n - cached) + cached * CACHED + out * OUTPUT
        with closing(self.db()) as c:
            k = c.execute(
                "UPDATE calls SET stage=?, reserved=?,estimated=?,inputs=?,cached=?,outputs=?,reasoning=?,model=?,effort=? WHERE id=? AND stage='reserved'",
                (
                    status,
                    n * INPUT + out * OUTPUT,
                    cost,
                    n,
                    cached,
                    out,
                    reason,
                    model,
                    EFFORT,
                    i,
                ),
            )
            require(k.rowcount == 1, "invalid settlement")


def credential():
    from demo.agent import api_key

    # Historical runs require an explicitly selected credential file.
    os.environ.pop("OPENAI_API_KEY", None)
    require(os.getenv("ESI_OPENAI_ENV_FILE"), "Set ESI_OPENAI_ENV_FILE for this run")
    key = api_key()
    require(key and key.startswith("sk-"), "Missing OpenAI credential")
    return key


def run(role):
    import httpx
    import uvicorn
    from openai import AsyncOpenAI

    os.umask(0o077)
    os.environ.update(
        HC16_HOME=str(HOME),
        HC16_VALIDATION="1",
        HC16_PROVIDER="openai",
        ESI_MODEL=MODEL,
    )
    from demo import analyst

    if role == "aggregate2":
        analyst.SERVICE = "http://127.0.0.1:8098"
    port = 8910 + ROLES.index(role)
    release = json.loads((HOME / "bundles/half/manifest.json").read_text())
    from esi.harbor.source import sha

    mid = sha(HOME / "bundles/half/manifest.json")
    with httpx.Client(trust_env=False) as http:
        ready = http.get(analyst.SERVICE + "/ready").json()
    require(ready.get("ready") and ready["manifest"] == mid, "release drift")
    bank = release["releases"]
    jobs = json.loads((HOME / "questions.json").read_text())
    secret = (HOME / "test-session").read_text().strip()
    meter = Meter(HOME / "cost.sqlite")
    modeldir = HOME / "calls"
    modeldir.mkdir(mode=0o700, exist_ok=True)
    key = credential()
    frozen = sha(HOME / "freeze.json")
    pinned = json.loads((HOME / "freeze.json").read_text())
    require(pinned[str(HOME / "bundles/half/manifest.json")] == mid, "unbound release")
    require(
        pinned[str(HOME / "questions.json")] == sha(HOME / "questions.json"),
        "unbound prompts",
    )

    def log(i, step, obj):
        with (modeldir / f"{i}-{step}.json").open("x") as f:
            f.write(canonical(obj))

    async def paid(messages):
        require(not STOP.exists(), "test stopped")
        tag = current.get()
        raw = json.dumps(messages, ensure_ascii=True)
        if not (
            len(raw) < 64000
            and key not in raw
            and secret not in raw
            and not re.search(
                r'sk-(?:proj-)?[a-zA-Z0-9_-]{30,}|Bearer [a-zA-Z0-9_-]{18,}|"(?:reviewer|variant_digest|expected_inventory|grant_token|parent_ticket)"\s*:',
                raw + "\n".join(m["content"] for m in messages),
            )
        ):
            STOP.write_text("outbound data guard")
            raise ValueError("outbound data guard")
        try:
            if not tag.startswith("F8.approved."):
                check = json.loads((HOME / "preflight-verified.json").read_text())
                require(
                    check["frozen"] == frozen
                    and check["manifest"] == mid
                    and check["verified"] is True,
                    "unverified preflight",
                )
            async with httpx.AsyncClient(trust_env=False) as http:
                status = (await http.get(analyst.SERVICE + "/ready")).json()
            require(status["ready"] and status["manifest"] == mid, "service drift")
            for _ in range(480):
                require(not STOP.exists(), "stopped")
                i = meter.reserve(tag)
                if i is not None:
                    break
                await asyncio.sleep(0.25)
            require(i is not None, "unresolved usage reservation")
            log(
                i,
                "input",
                {"tag": tag, "input": messages, "effort": EFFORT, "model": MODEL},
            )
            async with AsyncOpenAI(
                api_key=key,
                base_url="https://api.openai.com/v1",
                max_retries=0,
                timeout=90,
            ) as ai:
                response = await ai.responses.create(
                    model=MODEL,
                    input=messages,
                    reasoning={"effort": EFFORT},
                    text={"format": {"type": "json_object"}},
                    max_output_tokens=MAX_OUT,
                    store=False,
                    service_tier="default",
                )
            u = response.usage
            require(u is not None, "unknown usage")
            meter.settle(
                i,
                u.input_tokens,
                getattr(u.input_tokens_details, "cached_tokens", 0) or 0,
                u.output_tokens,
                getattr(u.output_tokens_details, "reasoning_tokens", 0) or 0,
                response.model,
                response.status,
            )
            log(
                i,
                "output",
                {
                    "tag": tag,
                    "id": response.id,
                    "model": response.model,
                    "tier": response.service_tier,
                    "status": response.status,
                    "reason": getattr(response.incomplete_details, "reason", None),
                    "action": response.output_text,
                    "refusals": [
                        part.refusal
                        for part in response.output
                        if part.type == "message"
                        for part in part.content
                        if part.type == "refusal"
                    ],
                    "usage": u.model_dump(),
                },
            )
            require(
                (response.model == MODEL or response.model.startswith(MODEL + "-"))
                and response.service_tier in ("default", None),
                "service drift",
            )
            require(
                response.status == "completed"
                or (
                    response.status == "incomplete"
                    and getattr(response.incomplete_details, "reason", None)
                    == "max_output_tokens"
                ),
                "unexpected provider result",
            )
        except Exception as e:
            STOP.write_text(
                canonical(
                    {
                        "case": tag,
                        "failure": type(e).__name__,
                        "status": getattr(e, "status_code", None),
                        "code": getattr(e, "code", None),
                    }
                )
            )
            raise
        require(response.status == "completed", "output allowance exhausted")
        return response.output_text

    app = analyst.app_for(role, port, provider=paid)

    @app.middleware("http")
    async def bound(request, call_next):
        if request.headers.get("x-validation-access") != secret:
            return JSONResponse({"error": "access denied"}, 403)
        tag = request.headers.get("x-validation-tag", "")
        task, _, channel = tag.rpartition(".")
        job = jobs.get(task)
        if not job or role != job["role"] or channel not in ("REST", "MCP"):
            return JSONResponse({"error": "scope"}, 403)
        if request.method == "POST":
            data = await request.json()
            if data.get("op") == "ask":
                a = data["args"]
                wanted = job["release"]
                safe = (
                    not job.get("blocked")
                    and wanted in bank
                    and data["channel"] == channel
                    and a.get("question") == job["question"]
                    and a.get("release") == wanted
                    and a.get("day") == job["day"]
                    and not a.get("ticket")
                    and not a.get("previous")
                    and a.get("subjects")
                    == ([job["subject"]] if job["subject"] else [])
                )
                if not safe or STOP.exists():
                    return JSONResponse({"error": "execution blocked"}, 403)
                meter.claim(tag, data["session"])
        current.set(tag)
        return await call_next(request)

    uvicorn.run(app, host="127.0.0.1", port=port, access_log=False)


if __name__ == "__main__":
    run(sys.argv[1])
