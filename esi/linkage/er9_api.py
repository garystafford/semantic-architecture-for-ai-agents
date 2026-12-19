"""Offline pricing and an explicitly enabled, metered Responses API adapter."""

import json
import math
import os
import time
from collections import Counter
from decimal import Decimal

from .er9_policy import FIELDS, INSTRUCTIONS, SCHEMA, STAGES, compact, eligible, view

MODEL = "gpt-6-luna"
# Nano-USD per token. Standard short context. Reserve cache-write pricing for all input.
INPUT, WRITE, OUTPUT = 100, 125, 500
LIMIT = 256
BILLION = 1_000_000_000


def request(case, s):
    return {
        "model": MODEL,
        "service_tier": "default",
        "store": False,
        "reasoning": {"effort": "none"},
        "instructions": INSTRUCTIONS,
        "input": compact(view(case, s)),
        "max_output_tokens": LIMIT,
        "text": {
            "format": {
                "type": "json_schema",
                "name": "resolution",
                "strict": True,
                "schema": SCHEMA,
            }
        },
    }


def price(payload):
    size = len(compact(payload).encode())
    # Planning heuristic only. Allow extra space for server-side message/schema formatting.
    estimated = math.ceil(size / 3) + 128
    maximum = size + 1024
    if maximum > 16000:
        raise ValueError("Unexpected prompt size")
    return {
        "calls": 1,
        "bytes": size,
        "estimated_input": estimated,
        "estimated_output": 90,
        "estimated_nusd": estimated * INPUT + 90 * OUTPUT,
        "reserve_nusd": maximum * WRITE + LIMIT * OUTPUT,
    }


def estimate(cases):
    stages = {}
    for s in STAGES:
        totals = Counter()
        for c in cases.values():
            if eligible(c, s):
                totals.update(price(request(c, s)))
        stages[s] = dict(totals)
    return stages


def parse(text):
    a = json.loads(text)
    if (
        not isinstance(a, dict)
        or set(a) != set(FIELDS)
        or a["decision"] not in ("match", "reject", "abstain")
        or any(not isinstance(a[f], str) for f in FIELDS if f != "citations")
        or not isinstance(a["citations"], list)
        or not all(isinstance(v, str) for v in a["citations"])
    ):
        raise ValueError("Unexpected structured response")
    return a


class Meter:
    def __init__(self, client, folder, cap):
        self.client = client
        self.cap = int(Decimal(str(cap)) * BILLION)
        self.reserved = 0
        self.cost = 0
        self.calls = 0
        self.journal = folder / "api.jsonl"
        self.journal.touch(exist_ok=False)

    def log(self, record):
        with self.journal.open("a") as f:
            print(compact(record), file=f, flush=True)
            os.fsync(f.fileno())

    def call(self, cohort, case, s):
        payload = request(case, s)
        amount = price(payload)["reserve_nusd"]
        if self.reserved + amount > self.cap:
            self.log({"stop": "budget", "stage": s, "cohort": cohort})
            raise RuntimeError("Budget exhausted")
        self.reserved += amount
        self.calls += 1
        self.log(
            {
                "event": "reserve",
                "call": self.calls,
                "cohort": cohort,
                "stage": s,
                "request": payload,
                "reserve_nusd": amount,
                "total_reserved_nusd": self.reserved,
            }
        )
        started = time.monotonic()
        try:
            result = self.client.responses.create(**payload)
            elapsed = time.monotonic() - started
            u = result.usage
            data = {
                "call": self.calls,
                "event": "response",
                "id": result.id,
                "seconds": elapsed,
                "status": result.status,
                "model": result.model,
                "output": result.output_text,
                "usage": u.model_dump() if u else None,
            }
            self.log(data)
            if (
                result.status != "completed"
                or not u
                or not u.input_tokens
                or u.output_tokens > LIMIT
            ):
                raise ValueError("Incomplete response or missing usage")
            cost = u.input_tokens * WRITE + u.output_tokens * OUTPUT
            self.cost += cost
            if cost > amount:
                raise ValueError("Provider usage exceeded reservation")
            refusal = any(
                getattr(c, "type", None) == "refusal"
                for item in result.output
                for c in getattr(item, "content", []) or []
            )
            if refusal:
                self.log({"event": "refusal", "call": self.calls})
                return None
            return parse(result.output_text)
        except Exception as exc:
            self.log(
                {"event": "stop", "call": self.calls, "exception": type(exc).__name__}
            )
            raise
