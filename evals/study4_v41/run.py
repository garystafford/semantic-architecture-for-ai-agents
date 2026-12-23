"""Responses loop and append-only evidence. Only the frozen launch schedule can run."""

import json
import os
import tracemalloc
from dataclasses import dataclass
from pathlib import Path
from time import monotonic

from .billing import CONTEXT, MAX_OUTPUT, micro_usd
from .contract import (
    ARMS,
    DEADLINE,
    MODEL,
    OUTPUT,
    PROMPT,
    ROOT,
    ROUNDS,
    Halt,
    digest,
    dump,
    filehash,
)
from .sources import Native
from .tools import Session, specifications

DEMO = "Which Meridian Global Holdings (GB) entities contribute to group credit usage, how much is drawn versus unused, and does the group exceed its limit?"
# This file is deliberately absent. An explicit versioned decision precedes provisioning.
APPROVALS = ROOT / "output/native/approvals"


class _Permit:
    def __init__(self, order):
        self.order = iter(order)

    def take(self, arm, role, question):
        if next(self.order, None) != [arm, role, question]:
            raise Halt("unapproved conversation")


def fingerprint():
    files = list(Path(__file__).parent.glob("*.py")) + [
        Path(__file__).with_name("requirements.txt")
    ]
    files += [
        ROOT / x
        for x in (
            "esi/local_auth.py",
            "esi/storage.py",
            "scripts/provision_native.py",
            "evals/study4_v41/network.ttl",
            "esi/finance.ttl",
            "esi/fibo.ttl",
            "esi/enterprise/store.py",
            "esi/enterprise/schema.py",
            "compose.data-sources.yaml",
            "docs/native-query-study-design-draft-4-1.md",
        )
    ]
    return {
        "files": {str(x.relative_to(ROOT)): filehash(x) for x in files},
        "tools": {a: digest(specifications(a)) for a in ARMS},
        "prompt": digest(PROMPT),
        "model": MODEL,
        "effort": "medium",
        "output": OUTPUT,
        "rounds": ROUNDS,
        "deadline": DEADLINE,
    }


class Journal:
    def __init__(self, path):
        self.path = path
        self.last = "start"
        self.start = monotonic()
        with path.open("x"):
            pass
        path.chmod(0o600)

    def __call__(self, event, **data):
        entry = dict(
            event=event, elapsed=monotonic() - self.start, previous=self.last, **data
        )
        self.last = digest(entry)
        with self.path.open("a") as f:
            f.write(dump(dict(entry, hash=self.last)) + "\n")
            f.flush()
            os.fsync(f.fileno())


def recover(path):
    previous = "start"
    events = []
    for line in path.read_text().splitlines():
        entry = json.loads(line)
        h = entry.pop("hash")
        if h != digest(entry) or entry["previous"] != previous:
            raise Halt("trace drift")
        previous = h
        events.append(entry)
    if not events or events[0]["event"] != "start" or events[-1]["event"] != "finish":
        raise Halt("interrupted attempt, preserve and reconcile")
    return events


@dataclass
class Ledger:
    # In millionths of a US dollar. Reserve an approved upper bound before each request.
    cap: float
    maximum_input: int
    spent: float = 0
    pending: float = 0

    def reserve(self):
        maximum = micro_usd(self.maximum_input, MAX_OUTPUT)
        if self.pending or self.spent + maximum > self.cap:
            raise Halt("budget hold")
        self.pending = maximum

    def reconcile(self, i, o, cached=0, writes=None):
        if not self.pending or not (
            0 <= i <= self.maximum_input and 0 <= o <= MAX_OUTPUT
        ):
            raise Halt("unreconciled usage")
        from .billing import metered

        self.spent += metered(i, o, cached, writes)
        self.pending = 0


def converse(
    arm, role, question, db, client, ledger, emit, *, offline=True, permit=None
):
    if not offline:
        if type(db) is not Native or not isinstance(permit, _Permit):
            raise Halt("live mode disabled")
        permit.take(arm, role, question)
    if offline and not getattr(client, "offline_script", False):
        raise Halt("scripted responses only")
    start = monotonic()
    emit(
        "start",
        mode="scripted" if offline else "live",
        arm=arm,
        role=role,
        question=question,
    )
    tracemalloc.start()
    try:
        session = Session(arm, role, db, emit)
        session.deadline = start + DEADLINE
        messages = [{"role": "user", "content": question}]
        answer = None
        reason = "round_limit"
        for step in range(1, ROUNDS + 1):
            left = DEADLINE - (monotonic() - start)
            if left <= 0:
                reason = "timeout"
                break
            if not offline and ledger.maximum_input != CONTEXT:
                raise Halt("live calls require full context reservation")
            ledger.reserve()
            emit("request", step=step, reserved=ledger.pending)
            r = client.responses.create(
                model=MODEL,
                reasoning={"effort": "medium"},
                input=list(messages),
                instructions=PROMPT
                + "\nRole: "
                + role
                + ". "
                + dump(
                    {
                        "sources": sorted(session.role.sources),
                        "identity": session.role.identity,
                        "indirect": session.role.indirect,
                    }
                ),
                tools=session.specs,
                store=False,
                service_tier="default",
                parallel_tool_calls=False,
                include=["reasoning.encrypted_content"],
                timeout=left,
            )
            if not r.usage:
                raise Halt("missing usage")
            i, o = r.usage.input_tokens, r.usage.output_tokens
            emit(
                "usage",
                inputs=i,
                outputs=o,
                model=r.model,
                response=r.id,
                effort=getattr(getattr(r, "reasoning", None), "effort", None),
                api_status=r.status,
                cache_write_tokens=getattr(
                    getattr(r.usage, "input_tokens_details", None),
                    "cache_write_tokens",
                    None,
                ),
                incomplete_reason=getattr(
                    getattr(r, "incomplete_details", None), "reason", None
                ),
                tier=getattr(r, "service_tier", None),
                step=step,
                cached=getattr(
                    getattr(r.usage, "input_tokens_details", None), "cached_tokens", 0
                ),
                reasoning=getattr(
                    getattr(r.usage, "output_tokens_details", None),
                    "reasoning_tokens",
                    0,
                ),
            )
            details = getattr(r.usage, "input_tokens_details", None)
            ledger.reconcile(
                i,
                o,
                getattr(details, "cached_tokens", 0),
                getattr(details, "cache_write_tokens", None),
            )
            if not offline and getattr(r, "service_tier", None) != "default":
                raise Halt("service tier mismatch")
            if (
                not offline
                and getattr(getattr(r, "reasoning", None), "effort", None) != "medium"
            ):
                raise Halt("unconfirmed reasoning effort")
            if r.model != MODEL:
                raise Halt("model drift")
            if monotonic() - start >= DEADLINE:
                reason = "timeout"
                break
            if r.status != "completed":
                reason = "incomplete"
                break
            messages.extend(r.output)
            calls = [item for item in r.output if item.type == "function_call"]
            if not calls:
                try:
                    answer = json.loads(r.output_text)
                except ValueError:
                    emit("invalid_output", text=r.output_text)
                    reason = "invalid_answer"
                else:
                    reason = "answer"
                if role != "analyst" and not (
                    isinstance(answer, dict)
                    and answer.get("status") == "denied"
                    and answer.get("answer") == "Restricted by role."
                    and all(
                        not v
                        for k, v in answer.items()
                        if k not in ("answer", "status")
                    )
                ):
                    emit("blocked_output", response_hash=digest(r.output_text))
                    raise Halt("restricted output blocked")
                break
            if len(calls) != 1:
                raise Halt("parallel call drift")
            c = calls[0]
            try:
                args = json.loads(c.arguments)
            except ValueError:
                args = {}
            result = session.call(c.name, args)
            messages.append(
                {
                    "type": "function_call_output",
                    "call_id": c.call_id,
                    "output": dump(result),
                }
            )
        emit(
            "finish",
            reason=reason,
            answer=answer,
            seconds=monotonic() - start,
            peak_python_bytes=tracemalloc.get_traced_memory()[1],
        )
        return answer
    except BaseException as exc:
        emit("suspended", fault=type(exc).__name__, unreconciled=ledger.pending)
        raise
    finally:
        tracemalloc.stop()


def live(*args):
    raise Halt("legacy launcher disabled")


def redacted(events):
    """Export only non-sensitive operational metadata. Raw audit journals remain private."""
    keys = {
        "event",
        "elapsed",
        "source",
        "tables",
        "number",
        "seconds",
        "inputs",
        "outputs",
        "step",
        "mode",
        "role",
        "arm",
        "tool",
        "engine",
        "mapped_seconds",
        "reason_seconds",
        "reason",
        "peak_python_bytes",
    }
    return [{k: v for k, v in e.items() if k in keys} for e in events]


def verify_readiness(manifest):
    for item in (
        "independent_review",
        "reviewed_demo",
        "cases",
        "answers",
        "selection",
        "graders",
        "permissions",
    ):
        value = manifest.get(item, "")
        if (
            not isinstance(value, str)
            or len(value) != 64
            or set(value) - set("0123456789abcdef")
        ):
            raise Halt("missing freeze evidence for " + item)
