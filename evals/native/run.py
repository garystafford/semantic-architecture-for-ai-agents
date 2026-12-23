"""Responses loop and append-only evidence. No approved live phases at present."""

import json
import os
import tracemalloc
from dataclasses import dataclass
from pathlib import Path
from time import monotonic

from .billing import CONTEXT, micro_usd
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
            "esi/finance.ttl",
            "esi/fibo.ttl",
            "esi/enterprise/store.py",
            "esi/enterprise/schema.py",
            "compose.data-sources.yaml",
            "docs/native-query-study-design-draft-3-2.md",
        )
    ]
    return {
        "files": {str(x.relative_to(ROOT)): filehash(x) for x in files},
        "tools": {a: digest(specifications(a)) for a in ARMS},
        "prompt": digest(PROMPT),
        "model": MODEL,
        "effort": "low",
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
        maximum = micro_usd(self.maximum_input, OUTPUT)
        if self.pending or self.spent + maximum > self.cap:
            raise Halt("budget hold")
        self.pending = maximum

    def reconcile(self, i, o):
        if not self.pending or not (0 <= i <= self.maximum_input and 0 <= o <= OUTPUT):
            raise Halt("unreconciled usage")
        self.spent += micro_usd(i, o)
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
                reasoning={"effort": "low"},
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
                parallel_tool_calls=False,
                include=["reasoning.encrypted_content"],
                max_output_tokens=OUTPUT,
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
            ledger.reconcile(i, o)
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


def live(phase, manifest, schedule, directory):
    """No command-line opt-in. No credential read until reviewed phase, schedule and source freeze match."""
    if phase not in ("demo", "demo-recovery", "score", "changed"):
        raise Halt("unknown phase")
    if phase == "changed":
        raise Halt("isolated changed-data environment not yet approved")
    if phase == "score":
        verify_readiness(manifest)
    path = APPROVALS / (phase + ".json")
    if not path.is_file():
        raise Halt("no paid authorization")
    approval = json.loads(path.read_text())
    schedule = json.loads(dump(schedule))
    if (
        not approval.get("spending_decision")
        or not approval.get("execution_decision")
        or approval["phase"] != phase
        or approval["micro_usd"] <= 0
        or approval["max_input"] != CONTEXT
        or directory != ROOT / "output/native" / phase / digest(approval)
        or len(schedule)
        != {"demo": 3, "demo-recovery": 2, "score": 270, "changed": 54}[phase]
        or (phase == "demo" and schedule != [[a, "analyst", DEMO] for a in ARMS])
        or (
            phase == "demo-recovery"
            and schedule != [[a, "analyst", DEMO] for a in "BE"]
        )
        or approval["manifest"] != digest(manifest)
        or manifest["code"] != fingerprint()
        or digest(schedule) != manifest["schedule"]
    ):
        raise Halt("phase not authorized or drift")
    from openai import OpenAI

    directory.mkdir(mode=0o700, parents=True, exist_ok=False)
    (directory / "freeze.json").write_text(
        dump({"manifest": manifest, "approval": approval})
    )
    permit = _Permit(schedule)
    ledger = Ledger(approval["micro_usd"], approval["max_input"])
    if phase == "demo-recovery":
        ledger.spent = verify_prior_demo(manifest)
    with Native() as db:
        if db.attest() != manifest["sources"]:
            raise Halt("starting state drift")
    try:
        with OpenAI(max_retries=0, base_url="https://api.openai.com/v1") as client:
            for idx, (arm, role, prompt) in enumerate(schedule):
                with Native() as db:
                    if db.versions != manifest["sources"]["versions"]:
                        raise Halt("source drift")
                    converse(
                        arm,
                        role,
                        prompt,
                        db,
                        client,
                        ledger,
                        Journal(directory / f"{idx:04}.jsonl"),
                        offline=False,
                        permit=permit,
                    )
                    from .grading import provenance

                    events = recover(directory / f"{idx:04}.jsonl")
                    provenance(events)
                    if phase in ("demo", "demo-recovery"):
                        from .review import preflight

                        result = preflight(events)
                        if result["missing"]:
                            raise Halt(
                                "review missing demo contributions before continuing"
                            )
    finally:
        with Native() as db:
            if db.attest() != manifest["sources"]:
                raise Halt("ending state drift")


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


def verify_prior_demo(manifest):
    """Carry forward the completed A attempt and the suspended B usage."""
    old = json.loads((APPROVALS / "demo.json").read_text())
    folder = ROOT / "output/native/demo" / digest(old)
    if sorted(folder.glob("*.jsonl")) != [folder / "0000.jsonl", folder / "0001.jsonl"]:
        raise Halt("invalid recovery range")
    spent = 0
    for index, arm in enumerate("AB"):
        path = folder / f"{index:04}.jsonl"
        if filehash(path) != manifest["prior_traces"][arm]:
            raise Halt("prior trace drift")
        events = [json.loads(s) for s in path.read_text().splitlines()]
        previous = "start"
        for e in events:
            h = e.pop("hash")
            if e["previous"] != previous or digest(e) != h:
                raise Halt("invalid prior journal")
            previous = h
        if (
            events[0]["arm"] != arm
            or events[0]["mode"] != "live"
            or events[0]["question"] != DEMO
        ):
            raise Halt("prior task mismatch")
        if arm == "A":
            recover(path)
        elif (
            events[-1]["event"] != "suspended"
            or events[-1]["fault"] != "Halt"
            or events[-1]["unreconciled"] != 0
        ):
            raise Halt("only the reconciled billing interruption is recoverable")
        requests = [e["step"] for e in events if e["event"] == "request"]
        usage = [e for e in events if e["event"] == "usage"]
        if requests != [e["step"] for e in usage] or any(
            e["model"] != MODEL for e in usage
        ):
            raise Halt("missing usage")
        spent += sum(micro_usd(e["inputs"], e["outputs"]) for e in usage)
    return spent
