"""Opt in to a single metered Sol regression across workers and retries."""

import asyncio
import json
import os
import re
import sqlite3
import sys
import time
from contextlib import closing
from pathlib import Path

from harbor.contract import digest, require

# Integer nanodollars. Reserve the entire short context at the highest short
# cache-write price, plus the app's output cap (including reasoning).
INPUT, CACHED, OUTPUT, CEILING_INPUT = 2000, 100, 10000, 5000
SHORT, MAX_OUTPUT = 272000, 1200
RESERVE = SHORT * CEILING_INPUT + MAX_OUTPUT * OUTPUT
LIMIT = 7_000_000_000
MODEL = "gpt-6.2-sol"


def init(folder):
    """Create once. All stages, including preflight and retries, share this file."""
    path = folder / "usage.sqlite"
    path.touch(mode=0o600, exist_ok=False)
    with closing(sqlite3.connect(path)) as db:
        db.execute("""CREATE TABLE calls(
            id INTEGER PRIMARY KEY, run TEXT, session TEXT, channel TEXT,
            request_hash TEXT, stamp REAL, reserved INTEGER, status TEXT,
            response_id TEXT UNIQUE, model TEXT, tier TEXT, inputs INTEGER,
            cached INTEGER, outputs INTEGER, reasoning INTEGER, estimate INTEGER,
            output_hash TEXT, error TEXT)""")
    return path


class Meter:
    def __init__(self, path, run):
        self.path = path.resolve(strict=True)
        self.run = run

    def db(self):
        # A misspelled or removed ledger must never start a new allowance.
        return sqlite3.connect(
            self.path.as_uri() + "?mode=rw", uri=True, isolation_level=None
        )

    def totals(self):
        with closing(self.db()) as db:
            db.row_factory = sqlite3.Row
            return dict(
                db.execute("""SELECT count(*) AS requests,
                coalesce(sum(status='pending'),0) AS pending,
                coalesce(sum(status='error'),0) AS errors,
                coalesce(sum(estimate),0) AS estimate,
                coalesce(sum(reserved),0) AS upper_bound,
                sum(inputs) AS inputs,sum(cached) AS cached,sum(outputs) AS outputs
                FROM calls""").fetchone()
            )

    def reserve(self, session, channel, fingerprint):
        with closing(self.db()) as db:
            db.execute("BEGIN IMMEDIATE")
            used, pending, errors = db.execute("""SELECT coalesce(sum(reserved),0),
                count(*) FILTER (WHERE status='pending'),
                count(*) FILTER (WHERE status='error') FROM calls""").fetchone()
            require(not errors, "unresolved provider error")
            if used + RESERVE >= LIMIT:
                require(pending, "spending limit reached")
                return None
            i = db.execute(
                """INSERT INTO calls(run,session,channel,request_hash,stamp,reserved,status)
                VALUES(?,?,?,?,?,?,'pending')""",
                (self.run, session, channel, fingerprint, time.time(), RESERVE),
            ).lastrowid
            db.commit()
            return i

    def settle(self, i, response):
        u = response.usage
        n, m = u.input_tokens, u.output_tokens
        c = getattr(u.input_tokens_details, "cached_tokens", 0) or 0
        reasoning = getattr(u.output_tokens_details, "reasoning_tokens", 0) or 0
        require(
            0 <= c <= n <= SHORT and 0 <= reasoning <= m <= MAX_OUTPUT,
            "unexpected usage",
        )
        require(
            response.id
            and (response.model == MODEL or response.model.startswith(MODEL + "-"))
            and response.service_tier == "default",
            "unexpected model or tier",
        )
        require(response.status in ("completed", "incomplete"), "provider status")
        with closing(self.db()) as db:
            cur = db.execute(
                """UPDATE calls SET status=?,response_id=?, model=?, tier=?,
                inputs=?,cached=?, outputs=?,reasoning=?,estimate=?,reserved=?,output_hash=?
                WHERE id=? AND status='pending'""",
                (
                    response.status,
                    response.id,
                    response.model,
                    response.service_tier,
                    n,
                    c,
                    m,
                    reasoning,
                    (n - c) * INPUT + c * CACHED + m * OUTPUT,
                    n * CEILING_INPUT + m * OUTPUT,
                    digest(response.output_text),
                    i,
                ),
            )
            require(cur.rowcount == 1, "missing reservation")

    async def create(self, api, params, session, channel):
        raw = json.dumps(params, ensure_ascii=False)
        require(
            len(raw.encode()) < 64000
            and not re.search(
                r"sk-(?:proj-)?[a-zA-Z0-9_-]{30,}|Bearer [a-zA-Z0-9_-]{18,}|grant_token|parent_ticket|expected_inventory",
                raw,
            ),
            "outbound request guard",
        )
        require(
            params["model"] == MODEL
            and params["max_output_tokens"] == MAX_OUTPUT
            and params.get("reasoning") == {"effort": "medium"}
            and params["store"] is False,
            "model settings changed",
        )
        fingerprint = digest(params)
        for _ in range(600):
            i = self.reserve(session, channel, fingerprint)
            if i is not None:
                break
            await asyncio.sleep(0.2)
        require(i is not None, "unresolved usage reservation")
        try:
            response = await api.responses.create(**params, service_tier="default")
            self.settle(i, response)
            return response
        except BaseException as exc:
            # Keep all reserved funds on unknown usage, even after a timeout.
            with closing(self.db()) as db:
                db.execute(
                    "UPDATE calls SET status='error',error=? WHERE id=? AND status='pending'",
                    (type(exc).__name__, i),
                )
            raise


def validation(folder):
    path = os.getenv("HC16_SOL_LEDGER")
    if path is None:
        require(os.getenv("HC16_PAID_ENABLED") != "1", "missing hosted ledger")
        os.environ.update(HC16_PROVIDER="ollama-validation", HC16_PAID_ENABLED="0")
        return None
    from demo.credentials import api_key

    require(
        os.getenv("HC16_PAID_ENABLED") == "1" and api_key(),
        "explicit hosted access required",
    )
    folder = folder.resolve()
    require(Path(path).resolve() == folder.parent / "usage.sqlite", "wrong ledger")
    meter = Meter(Path(path), folder.name)
    require(not meter.totals()["errors"], "unresolved provider error")
    os.environ["HC16_PROVIDER"] = "openai"
    return meter


def reconcile(base, final, direct, blocked):
    """Link every selected AI submission to its actual hosted responses."""
    from collections import defaultdict

    meter = Meter(base / "usage.sqlite", "audit")
    totals = meter.totals()
    require(
        not totals["errors"]
        and not totals["pending"]
        and totals["upper_bound"] < LIMIT,
        "unresolved usage",
    )
    calls = defaultdict(list)
    with closing(meter.db()) as db:
        for (
            run,
            session,
            ch,
            status,
            model,
            tier,
            output_hash,
            response_id,
        ) in db.execute(
            "SELECT run,session,channel,status,model,tier,output_hash,response_id FROM calls ORDER BY id"
        ):
            require(
                response_id
                and (model == MODEL or model.startswith(MODEL + "-"))
                and tier == "default",
                "model drift",
            )
            calls[run, session, ch].append((output_hash, status))

    selected = set()
    followups = set()
    charged_sessions = {tag[1] for tag in calls}
    for results in (final, direct):
        for key, (_, run) in results.items():
            case, ch = key.rsplit(".", 1)
            item = json.loads((base / run / f"{key}.json").read_text())
            if case in blocked:
                for event in item.get("events", []):
                    request = event["request"]
                    require(
                        request["op"] != "ask"
                        and request["session"] not in charged_sessions,
                        "blocked model request",
                    )
                continue
            if "events" in item:
                (ask,) = [
                    ev["request"]
                    for ev in item["events"]
                    if ev["request"]["op"] == "ask"
                ]
                require(ask["channel"] == ch, "browser channel mismatch")
                session = ask["session"]
                if case in {
                    "U2.rollover",
                    "U4.rollover",
                    "U2.retry",
                    "U2.five_then_six",
                    "U2.six_then_five",
                }:
                    successor = item[
                        "successor" if case.endswith(".rollover") else "overlap"
                    ]
                    (other,) = [
                        ev["request"]
                        for ev in successor["events"]
                        if ev["request"]["op"] == "ask"
                    ]
                    replacement = (run, other["session"], other["channel"])
                    require(
                        replacement in calls
                        and replacement not in followups
                        and other["session"] != session
                        and other["channel"] == successor["ch"],
                        "missing follow-up call",
                    )
                    followups.add(replacement)
            else:
                session = item["interaction"]
            tag = run, session, ch
            require(
                tag not in selected and tag in calls, "missing or reused interaction"
            )
            selected.add(tag)
    require(selected.isdisjoint(followups), "reused follow-up")
    verified = set()
    for run in {tag[0] for tag in calls}:
        for f in (base / run / "host").glob("*.json"):
            event = json.loads(f.read_text())
            if event["action"] != "ask":
                continue
            tag = run, event["interaction"], event["channel"]
            require(
                tag in calls
                and tag not in verified
                and event.get("model_config")
                == {
                    "provider": "openai",
                    "id": MODEL,
                    "effort": "medium",
                    "enabled": True,
                },
                "unmetered, duplicate or wrong provider",
            )
            require(
                calls[tag]
                == [(digest(raw), "completed") for raw in event["raw_model_outputs"]],
                "provider output mismatch",
            )
            verified.add(tag)
    require(verified == calls.keys(), "missing host receipt")
    excluded = verified - selected - followups
    return {
        "model": MODEL,
        "effort": "medium",
        "submissions": len(selected),
        "followup_submissions": len(followups),
        "selected_calls": sum(len(calls[k]) for k in selected | followups),
        "other_calls_by_run": {
            name: sum(len(calls[k]) for k in excluded if k[0] == name)
            for name in sorted({k[0] for k in excluded})
        },
        "all_attempts_nanodollars": totals,
    }


if __name__ == "__main__":
    os.umask(0o077)
    action, base = sys.argv[1:]
    folder = Path(base)
    if action == "init":
        print(init(folder))
    elif action == "status":
        print(Meter(folder / "usage.sqlite", "").totals())
    else:
        raise SystemExit("use init or status and a regression directory")
