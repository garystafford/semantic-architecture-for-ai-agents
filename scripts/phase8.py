"""Single authorized unscored run. No scores, automatic retries or key persistence."""

import json
import os
import re
from pathlib import Path
from time import monotonic

from openai import OpenAI

from demo.agent import api_key
from demo.harbor_agent import answer, require
from esi.agent import DEFAULT_MODEL, LoopError
from esi.harbor.source import canonical, sha
from scripts.phase8_checks import (
    RELEASE,
    ROOT,
    check_release,
    collect,
    headers,
    listing,
    now,
    read,
    verify,
    write,
)

QUESTIONS = {
    "analyst": "At 31 December 2025, what was the consolidated exposure of Meridian Global Holdings in the UK, including indirect subsidiaries? Show the current position against its approved limit. If Harbor adds a $50 million commitment and proposes a $350 million group limit, how much would the group use and by how much would it exceed the proposed limit? Cite the limit record.",
    "aggregate": "Report the authorized whole-group total and completeness status.",
    "portfolio": "At 31 December 2025, what is Harbor Credit's consolidated gross exposure to European manufacturing parents rated below investment grade, including their controlled subsidiaries worldwide? What share of the entire corporate book does this represent? Explain any limits on the answer and reconcile the book in USD.",
}
CASES = [(role, interface) for role in QUESTIONS for interface in ("REST", "MCP")]
# Integer nanodollars, standard short-context prices. Charge the full input
# rate for enforcing the ceiling, including all cached tokens.
CAP = 100_000_000
INPUT = 100
CACHED = 10
OUTPUT = 500
SHORT = 272000
MAX_OUTPUT = 2200
RESERVE = SHORT * INPUT + MAX_OUTPUT * OUTPUT
APP = Path("demo/harbor_agent.py")
FILES = [
    APP,
    Path("demo/agent.py"),
    Path("scripts/phase8.py"),
    Path("scripts/phase8_checks.py"),
    Path("scripts/full_audit.py"),
    Path("docs/harbor-preflight-plan.md"),
]


def plan():
    return {
        "id": "harbor-v1.4-phase8-1",
        "release": RELEASE,
        "model": DEFAULT_MODEL,
        "max_nanodollars": CAP,
        "rates": [INPUT, CACHED, OUTPUT],
        "questions": QUESTIONS,
        "cases": [list(c) for c in CASES],
        "files": {str(p): sha(p) for p in FILES},
    }


def log(path, event):
    with path.open("a") as f:
        print(canonical({"at": now(), **event}), file=f, flush=True)
        os.fsync(f.fileno())


def expose(message):
    if isinstance(message, dict):
        return message
    if message.type == "function_call":
        return {
            "type": message.type,
            "call_id": message.call_id,
            "name": message.name,
            "arguments": message.arguments,
        }
    # Never retain hidden reasoning, summaries, or encrypted reasoning fields.
    return {"type": message.type}


class Budget:
    def __init__(self, path):
        self.path = path
        self.ceiling_used = 0
        self.estimate = 0
        self.count = 0
        self.pending = False

    def reserve(self, case):
        require(
            not self.pending and self.ceiling_used + RESERVE <= CAP,
            "Insufficient approved budget",
        )
        self.pending = True
        self.count += 1
        log(
            self.path,
            {
                "case": case,
                "reservation": RESERVE,
                "request": self.count,
                "prior": self.ceiling_used,
            },
        )

    def settle(self, case, usage):
        n = usage.input_tokens
        cached = (
            getattr(getattr(usage, "input_tokens_details", None), "cached_tokens", 0)
            or 0
        )
        out = usage.output_tokens
        require(
            self.pending and 0 <= cached <= n <= SHORT and 0 <= out <= MAX_OUTPUT,
            "Invalid usage",
        )
        cost = (n - cached) * INPUT + cached * CACHED + out * OUTPUT
        self.ceiling_used += n * INPUT + out * OUTPUT
        self.estimate += cost
        self.pending = False
        log(
            self.path,
            {
                "case": case,
                "request": self.count,
                "input": n,
                "cached": cached,
                "output": out,
                "estimated_nanodollars": cost,
                "cumulative_upper": self.ceiling_used,
            },
        )


class Meter:
    def __init__(self, client, budget, folder, role):
        self.responses = self
        self.client = client
        self.budget = budget
        self.folder = folder
        self.role = role
        self.round = 0

    def create(self, **kwargs):
        self.round += 1
        require(
            kwargs["model"] == DEFAULT_MODEL == "gpt-6-luna"
            and kwargs["max_output_tokens"] == MAX_OUTPUT
            and kwargs["store"] is False
            and kwargs["parallel_tool_calls"] is False
            and kwargs["reasoning"] == {"effort": "low"},
            "Unexpected model settings",
        )
        require(self.round <= 8 and self.client.max_retries == 0, "Attempt limit")
        # Include prior encrypted items when bounding request size, never in logs.
        raw = json.dumps(
            kwargs, default=lambda item: item.model_dump(mode="json"), ensure_ascii=True
        )
        require(len(raw) < 64000, "Request exceeds short-context guard")
        public = {**kwargs, "input": [expose(m) for m in kwargs["input"]]}
        key = getattr(self.client, "api_key", None)
        require(
            (not key or key not in raw)
            and not re.search(r"sk-(?:proj-)?[a-zA-Z0-9_-]{30,}", canonical(public)),
            "Unexpected credential",
        )
        if self.role == "aggregate":
            require(
                {t["name"] for t in kwargs["tools"]}
                == {"find_entities", "analyze_exposure"}
                and not re.search(
                    "Meridian|by_company|control_sources|source_id|analysis_ref|limit_breach|K[A-F0-9]{16}",
                    canonical(public),
                ),
                "Private detail in aggregate prompt",
            )
        name = self.folder.name
        path = self.folder / "model.jsonl"
        log(path, {"round": self.round, "request": public})
        self.budget.reserve(name)
        start = monotonic()
        response = self.client.responses.create(service_tier="default", **kwargs)
        require(response.usage is not None, "Unknown usage")
        self.budget.settle(name, response.usage)
        log(
            path,
            {
                "round": self.round,
                "id": response.id,
                "model": response.model,
                "status": response.status,
                "service_tier": response.service_tier,
                "seconds": monotonic() - start,
                "input_tokens": response.usage.input_tokens,
                "output_tokens": response.usage.output_tokens,
                "calls": [
                    expose(m) for m in response.output if m.type == "function_call"
                ],
                "model_text": response.output_text,
            },
        )
        require(
            response.status == "completed"
            and response.model.startswith(DEFAULT_MODEL)
            and response.service_tier in ("default", None),
            "Model or response drift",
        )
        return response


def run_case(work, role, transport, client, budget):
    folder = work / (role + "-" + transport)
    folder.mkdir()
    h = headers(role)
    events = []

    def emit(e):
        events.append(e)
        log(folder / "host.jsonl", e)
        if e["type"] == "result":
            require(
                not (isinstance(e["result"], dict) and "error" in e["result"]),
                "Tool rejected the call",
            )

    print(now(), "Starting", folder.name, flush=True)
    before = listing()
    start = monotonic()
    try:
        displayed = answer(
            role,
            transport,
            h,
            QUESTIONS[role],
            DEFAULT_MODEL,
            Meter(client, budget, folder, role),
            emit,
            RELEASE,
        )
        elapsed = monotonic() - start
    finally:
        audited = collect(folder, before)
    receipts = verify(folder, audited, role, transport, h["x-interaction"], events)
    if role == "aggregate":
        require(
            displayed
            == "$322,000,000 USD · resolved_scope · " + audited[-1]["confirmed"],
            "Unexpected aggregate answer",
        )
    write(
        folder / "verified.json",
        {
            "role": role,
            "transport": transport,
            "seconds": elapsed,
            "answer": displayed,
            "checks": receipts,
        },
    )
    print(
        now(),
        "Verified",
        folder.name,
        "cumulative estimated USD",
        budget.estimate / 1e9,
        flush=True,
    )


def main():
    os.umask(0o077)
    require(read(ROOT / "freeze.json") == plan(), "Preflight definition changed")
    local = read(ROOT / "local-passed.json")
    require(
        local["release"] == RELEASE
        and local["paid_calls"] == 0
        and len(local["denied"]) == 4
        and local["events"] == 22,
        "Missing local checks",
    )
    check_release()
    # Historical runs require an explicitly selected credential file.
    os.environ.pop("OPENAI_API_KEY", None)
    require(os.getenv("ESI_OPENAI_ENV_FILE"), "Set ESI_OPENAI_ENV_FILE for this run")
    key = api_key()
    require(key and key.startswith("sk-"), "Missing OpenAI credential")
    work = ROOT / "preflight-1"
    work.mkdir()
    write(work / "contract.json", plan())
    budget = Budget(work / "usage.jsonl")
    try:
        with OpenAI(
            api_key=key, base_url="https://api.openai.com/v1", timeout=75, max_retries=0
        ) as client:
            for role, transport in CASES:
                require(plan() == read(work / "contract.json"), "Host changed")
                run_case(work, role, transport, client, budget)
        check_release()
        write(
            work / "complete.json",
            {
                "release": RELEASE,
                "requests": budget.count,
                "estimated_nanodollars": budget.estimate,
                "uncached_upper": budget.ceiling_used,
            },
        )
    except Exception as exc:  # noqa: BLE001 - keep provider and service errors private
        failure = {
            "class": type(exc).__name__,
            "reason": str(exc) if isinstance(exc, LoopError) else "Stopped",
            "unsettled": budget.pending,
            "status": getattr(exc, "status_code", None),
            "code": getattr(exc, "code", None),
        }
        write(work / "stopped.json", failure)
        print(canonical(failure), flush=True)
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
