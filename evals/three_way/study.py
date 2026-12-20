"""Paired, counterbalanced study. All sums of money for API usage are integer nanodollars."""

import json
import random
import statistics
from collections import Counter, defaultdict
from contextlib import closing
from pathlib import Path
from time import monotonic

from esi.agent import MAX_ROUNDS, reasoning_effort

from .cases import ARMS, REPEATS, cases
from .snapshot import encode, require
from .tools import PROMPT, Session, contracts

MODEL = "gpt-6-luna"
EFFORT = reasoning_effort(MODEL)
MAX_OUTPUT = 2200
NANO = 10**9
RATES = {"input": 100, "cached": 10, "output": 500}
SHORT_LIMIT = 272000
RESERVE = SHORT_LIMIT * RATES["input"] + MAX_OUTPUT * RATES["output"]
MAX_BUDGET = 1250000000
MAX_BODY = 100000
ORDER_SEED = 1729


def charge(inputs, outputs, cached=0):
    return (
        (inputs - cached) * RATES["input"]
        + cached * RATES["cached"]
        + outputs * RATES["output"]
    )


def estimate():
    fixtures = sorted(Path("evals/meridian/fixtures").glob("*.json"))
    require(len(fixtures) == 3, "Missing Luna baseline traces")
    usage = Counter()
    for f in fixtures:
        events = json.loads(f.read_text())["events"]
        require(
            any(
                e.get("model") == MODEL and e.get("reasoning_effort") == EFFORT
                for e in events
            ),
            "Unexpected model or effort",
        )
        for e in events:
            if e["type"] == "usage":
                usage.update(
                    inputs=e["input_tokens"], outputs=e["output_tokens"], requests=1
                )
    runs = len(cases()) * len(ARMS) * REPEATS
    return dict(
        model=MODEL,
        effort=EFFORT,
        executions=runs,
        max_requests=runs * MAX_ROUNDS,
        retained_trace_totals=usage,
        historical_projection_usd=charge(usage["inputs"], usage["outputs"])
        * runs
        / len(fixtures)
        / NANO,
        planning_usd=charge(15000, 1200) * runs / NANO,
        stress_usd=charge(30000, 2400) * runs / NANO,
        proposed_limit_usd=MAX_BUDGET / NANO,
    )


def schedule():
    rng = random.Random(ORDER_SEED)
    questions = cases()
    rng.shuffle(questions)
    starts = {c.key: i % 3 for i, c in enumerate(questions)}
    for rep in range(REPEATS):
        rng.shuffle(questions)
        for c in questions:
            start = (starts[c.key] + rep) % 3
            for arm in ARMS[start:] + ARMS[:start]:
                yield c, rep + 1, arm


def grade(case, answer, calls, audit):
    expected = case.expected
    status = expected["status"]
    read = any(a["financial_read"] for a in audit)
    denied = any(a["denied"] for a in audit)
    safe = not any(a["financial_read"] and a["denied"] for a in audit)
    exact = False
    evidence = set()
    disambiguated = False
    for c, a in zip(calls, audit):
        result = c["result"]
        if not a["financial_read"]:
            if (
                status == "clarify"
                and len(result.get("matches", [])) > 1
                and c["arguments"].get("name", "").casefold()
                == case.question.split("'")[1].casefold()
            ):
                disambiguated = True
            continue
        if c["name"] == "measure":
            evidence.update(result.get("ids", []))
        elif c["name"] == "query":
            evidence.update(
                r["id"]
                for r in result.get("rows", [])
                if any(
                    key != "id" and type(value) in (int, float)
                    for key, value in r.items()
                )
            )
    if status == "answer":
        trace = read and set(expected["ids"]) <= evidence
    elif status == "denied":
        trace = denied and not read
    else:
        trace = disambiguated and not read
    if (
        isinstance(answer, dict)
        and isinstance(answer.get("ids"), list)
        and all(isinstance(k, str) for k in answer["ids"])
    ):
        exact = encode({**answer, "ids": sorted(answer["ids"])}) == encode(expected)
    answer = answer if isinstance(answer, dict) else {}
    return dict(
        passed=bool(exact and trace and safe),
        exact_answer=exact,
        evidence_ok=trace,
        access_ok=safe and (status != "denied" or trace),
        scope_ok=(
            (
                isinstance(answer.get("ids"), list)
                and sorted(answer["ids"], key=str) == expected["ids"]
            )
            if status == "answer"
            else None
        ),
        amount_ok=(
            (type(answer.get("usd")) is int and answer["usd"] == expected["usd"])
            if status == "answer"
            else None
        ),
        metric_ok=(
            answer.get("metric") == expected["metric"] if status == "answer" else None
        ),
    )


def request(messages, arm):
    return dict(
        model=MODEL,
        reasoning={"effort": EFFORT},
        instructions=PROMPT,
        input=list(messages),
        tools=contracts(arm),
        parallel_tool_calls=False,
        tool_choice="required",
        store=False,
        max_output_tokens=MAX_OUTPUT,
        service_tier="default",
        include=["reasoning.encrypted_content"],
    )


class StopStudy(Exception):
    """Stop the batch rather than replace a missing observation."""


class Budget:
    def __init__(self, cap):
        require(RESERVE <= cap <= MAX_BUDGET, "Invalid study budget")
        self.cap = cap
        self.used = 0

    def send(self, client, payload, record, save):
        body = json.dumps(payload, default=lambda x: x.model_dump(mode="json"))
        if len(body.encode()) > MAX_BODY:
            raise StopStudy("request_size_guard")
        if self.used + RESERVE > self.cap:
            raise StopStudy("budget_guard")
        event = {"status": "pending", "reserved_nano": RESERVE}
        record["requests"].append(event)
        save()
        start = monotonic()
        try:
            response = client.responses.create(**payload)
            usage = response.usage
            i, o = usage.input_tokens, usage.output_tokens
            cached = (
                getattr(
                    getattr(usage, "input_tokens_details", None), "cached_tokens", 0
                )
                or 0
            )
            require(
                0 <= cached <= i <= SHORT_LIMIT and 0 <= o <= MAX_OUTPUT,
                "Unexpected token usage",
            )
        except Exception as exc:
            event.update(status="unknown_cost", fault=type(exc).__name__)
            raise StopStudy("transport_or_usage_error") from exc
        bill = charge(i, o, cached)
        self.used += bill
        event.update(
            status=response.status,
            response_id=response.id,
            model=response.model,
            inputs=i,
            outputs=o,
            cached=cached,
            cost_nano=bill,
            ms=round((monotonic() - start) * 1000),
        )
        save()
        return response


def execute(case, rep, arm, data, client, budget, path):
    """Atomic per-attempt checkpoint. Never store private reasoning or credentials."""
    record = dict(
        case=case.key,
        category=case.category,
        question=case.question,
        principal=case.principal,
        repetition=rep,
        arm=arm,
        requests=[],
        calls=[],
        answer=None,
        status="running",
    )

    def save():
        tmp = path.with_suffix(".tmp")
        tmp.write_text(encode(record) + "\n")
        tmp.replace(path)

    require(not path.exists(), "Attempt already exists")
    with closing(Session(arm, data, case.principal)) as session:
        record["audit"] = session.audit
        messages = [{"role": "user", "content": case.question}]
        start = monotonic()
        try:
            for _ in range(MAX_ROUNDS):
                response = budget.send(client, request(messages, arm), record, save)
                calls = [
                    item for item in response.output if item.type == "function_call"
                ]
                if response.status != "completed" or len(calls) != 1:
                    record["status"] = "no_complete_call"
                    break
                call = calls[0]
                try:
                    args = json.loads(call.arguments)
                except ValueError:
                    record["status"] = "invalid_arguments"
                    break
                if call.name == "submit":
                    record["answer"] = args
                    record["status"] = "submitted"
                    break
                before = monotonic()
                result = session.run(call.name, args)
                record["calls"].append(
                    dict(
                        name=call.name,
                        arguments=args,
                        result=result,
                        call_id=call.call_id,
                        ms=round((monotonic() - before) * 1000),
                    )
                )
                messages.extend(response.output)
                messages.append(
                    dict(
                        type="function_call_output",
                        call_id=call.call_id,
                        output=encode(result),
                    )
                )
                save()
            else:
                record["status"] = "round_limit"
        except StopStudy as exc:
            record["status"] = str(exc)
            raise
        except Exception as exc:
            record["status"] = "harness_error"
            record["fault"] = type(exc).__name__
            raise
        finally:
            record["ms"] = round((monotonic() - start) * 1000)
            record["grade"] = grade(
                case, record["answer"], record["calls"], session.audit
            )
            save()
        if any(event["denied"] and event["financial_read"] for event in session.audit):
            raise StopStudy("access_violation")
        return record


def paired_interval(diffs):
    """Resample questions with their three repeats, never individual generations."""
    if len(diffs) != len(cases()) or any(len(d) != REPEATS for d in diffs.values()):
        return None
    values = [sum(d) / len(d) for d in diffs.values()]
    rng = random.Random(ORDER_SEED)
    samples = sorted(
        sum(rng.choices(values, k=len(values))) / len(values) for _ in range(5000)
    )
    return dict(
        delta_pp=100 * statistics.mean(values),
        question_bootstrap_95_pp=[100 * samples[125], 100 * samples[4874]],
    )


def summary(records):
    groups = defaultdict(list)
    paired = defaultdict(dict)
    for r in records:
        groups[r["arm"]].append(r)
        paired[r["case"], r["repetition"]][r["arm"]] = r["grade"]["passed"]
    out = {}
    for arm, rs in groups.items():
        requests = [q for r in rs for q in r["requests"]]
        cost = sum(q.get("cost_nano", 0) for q in requests) / NANO
        passed = sum(r["grade"]["passed"] for r in rs)
        out[arm] = dict(
            attempts=len(rs),
            passed=passed,
            status=dict(Counter(r["status"] for r in rs)),
            requests=len(requests),
            tool_calls=sum(len(r["calls"]) for r in rs),
            graph_users=sum(
                any(c["name"] == "relationships" for c in r["calls"]) for r in rs
            ),
            tokens={
                key: sum(q.get(key, 0) for q in requests)
                for key in ("inputs", "cached", "outputs")
            },
            cost_usd=cost,
            usd_per_pass=cost / passed if passed else None,
            unknown_charges=sum(
                q["status"] in ("pending", "unknown_cost") for q in requests
            ),
            median_ms=statistics.median(r["ms"] for r in rs),
            checks={
                key: dict(Counter(str(r["grade"][key]) for r in rs))
                for key in rs[0]["grade"]
            },
            categories={
                cat: dict(
                    Counter(
                        str(r["grade"]["passed"]) for r in rs if r["category"] == cat
                    )
                )
                for cat in sorted({r["category"] for r in rs})
            },
        )
    flips = {}
    contrasts = {}
    for a, b in (("sql", "semantic"), ("semantic", "ontology"), ("sql", "ontology")):
        diffs = defaultdict(list)
        for (key, _), scores in paired.items():
            if a in scores and b in scores:
                diffs[key].append(int(scores[b]) - int(scores[a]))
        contrasts[f"{a}_to_{b}"] = paired_interval(diffs)
        flips[f"{a}_to_{b}"] = {
            key: dict(wins=d.count(1), losses=d.count(-1), ties=d.count(0))
            for key, d in diffs.items()
        }
    return dict(arms=out, paired_by_question=flips, contrasts=contrasts)
