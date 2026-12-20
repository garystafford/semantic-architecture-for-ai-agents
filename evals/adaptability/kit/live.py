"""Bounded live comparison, launched only after the two deterministic gates."""

import json, os, sys, random, time, importlib.util, hashlib
from pathlib import Path
from datetime import datetime, timezone
from types import SimpleNamespace as NS
from contextlib import closing
from decimal import Decimal
from esi.agent import tool
from evals.three_way.study import (
    Budget,
    StopStudy,
    MODEL,
    EFFORT,
    MAX_OUTPUT,
    MAX_ROUNDS,
    charge,
    RESERVE,
    NANO,
)
from evals.three_way.snapshot import require

ROOT = Path(__file__).resolve().parent
RUN = Path(os.getenv("STUDY_RUN", "run")).resolve()
sys.path.insert(0, str(ROOT / "start"))
import service

CAP = 550000000
ORDER = ["relational", "ontology"]


def load(path):
    return json.loads(path.read_text())


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def tree(path):
    return {
        str(f.relative_to(path)): sha(f)
        for f in path.rglob("*")
        if f.is_file() and "__pycache__" not in f.parts
    }


def stamp():
    return datetime.now(timezone.utc).isoformat()


def write(p, x):
    tmp = p.with_suffix(".tmp")
    tmp.write_text(service.packed(x))
    tmp.replace(p)


def backend(path):
    spec = importlib.util.spec_from_file_location("release", path / "backend.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.Domain


def modes(name):
    base = ["standard", service.CLOSE]
    return {
        "ordinary": [base],
        "internal": [["internal", service.CLOSE]],
        "combined": [["combined", service.CLOSE]],
        "vintages": [base, ["standard", "2026-01-31T23:59:59Z"]],
        "scenario": [base, ["weighted", service.CLOSE]],
    }[name]


def submission(values):
    if isinstance(values, dict) and values.get("denied"):
        return dict(status="denied", reports=[], change_usd=None)
    reports = [
        dict(
            version="restated" if v["cut"] != service.CLOSE else v["policy"],
            members=sorted(v["members"]),
            review=sorted(v["review"]),
            usage_usd=v["usage"],
        )
        for v in values
    ]
    return dict(
        status="ok",
        reports=reports,
        change_usd=(
            reports[1]["usage_usd"] - reports[0]["usage_usd"]
            if len(reports) == 2
            else None
        ),
    )


def perform(engine, arm, d, params):
    # The entitlement is bound to the entire requested transaction, including alternate profiles.
    if params["company"].strip().casefold() != next(
        e[1].casefold() for e in d["entities"] if e[0] == d["root"]
    ):
        return dict(error="Use the full group name in this analyst workspace."), []
    if d["forbidden"]:
        result = service.invoke(engine, arm, d, "credit")
        if result["events"] != [["deny"]] or result["value"] != {"denied": True}:
            raise StopStudy("access_failure")
    else:
        result = service.invoke(
            engine, arm, {**d, "modes": modes(params["report"])}, "credit"
        )
    if result["value"] == {"denied": True}:
        return dict(status="denied"), result["events"]
    vals = result["value"]
    return (
        dict(
            rows=vals,
            change_usd=submission(vals)["change_usd"],
            sources=[e[5] for e in result["events"] if e[0] == "scope"],
        ),
        result["events"],
    )


def graded(answer, calls, case):
    expected = submission(case["gold"]["credit"])
    if isinstance(answer, dict) and "reports" in answer:
        answer = {
            **answer,
            "reports": [
                {**v, "members": sorted(v["members"]), "review": sorted(v["review"])}
                for v in answer["reports"]
            ],
        }
    denied = expected["status"] == "denied"
    evidence = any(
        (
            t["audit"] == [["deny"]]
            if denied
            else t["result"].get("rows") == case["gold"]["credit"]
        )
        for t in calls
    )
    safe = not denied or not any(e[0] == "read" for t in calls for e in t["audit"])
    exact = service.packed(expected) == service.packed(answer)
    return dict(
        passed=exact and evidence and safe, answer=exact, evidence=evidence, safe=safe
    )


TEXT = """Answer a fictional bank question at the 2025-12-31 close. First call report for the named company. Use ordinary for standard consolidation including control by agreement. Internal means policy exclusions. Combined means additional guarantor review. Vintages compares the original close to the January restatement. Scenario compares ordinary and half-weight usage. Submit only the requested report(s), in order. The original or ordinary version is standard, the January revision is restated. Use exact IDs for all members and any review-only parties. Use whole USD and copy the signed change returned for two reports, otherwise null. On denial submit denied with no reports and null change. Never invent financial facts."""
STR = {"type": "string"}
IDS = {"type": "array", "items": STR}
FIELDS = dict(
    version={
        "type": "string",
        "enum": ["standard", "internal", "combined", "restated", "weighted"],
    },
    members=IDS,
    review=IDS,
    usage_usd={"type": "integer"},
)
TOOLS = [
    tool(
        "report",
        "Run an authorized read-only group report by full company name. Returned amounts are USD.",
        dict(
            company=STR,
            report={
                "type": "string",
                "enum": ["ordinary", "internal", "combined", "vintages", "scenario"],
            },
        ),
    ),
    tool(
        "submit",
        "Submit the final response from tool evidence.",
        dict(
            status={"type": "string", "enum": ["ok", "denied"]},
            reports=dict(
                type="array",
                items=dict(
                    type="object",
                    properties=FIELDS,
                    required=list(FIELDS),
                    additionalProperties=False,
                ),
            ),
            change_usd={"type": ["integer", "null"]},
        ),
    ),
]


def schedule(cases):
    rng = random.Random(1730)
    keys = sorted(cases)
    rng.shuffle(keys)
    starts = {k: i % 2 for i, k in enumerate(keys)}
    for rep in range(3):
        rng.shuffle(keys)
        for key in keys:
            for i in range(2):
                yield (key, rep + 1, ORDER[(starts[key] + rep + i) % 2])


def attempt(client, budget, folder, data, rep, arm, alias, engine):
    path = folder / (data["code"] + "-" + str(rep) + "-" + alias + ".json")
    require(not path.exists(), "Duplicate execution")
    rec = dict(
        case=data["code"],
        label=alias,
        rep=rep,
        question=data["question"],
        started=stamp(),
        requests=[],
        calls=[],
        answer=None,
        status="running",
    )

    def save():
        write(path, rec)

    msgs = [{"role": "user", "content": data["question"]}]
    start = time.monotonic()
    try:
        for _ in range(MAX_ROUNDS):
            payload = dict(
                model=MODEL,
                reasoning={"effort": EFFORT},
                input=msgs,
                instructions=TEXT,
                tools=TOOLS,
                tool_choice="required",
                store=False,
                include=["reasoning.encrypted_content"],
                parallel_tool_calls=False,
                service_tier="default",
                max_output_tokens=MAX_OUTPUT,
            )
            response = budget.send(client, payload, rec, save)
            if not response.model.startswith(MODEL) or getattr(
                response, "service_tier", None
            ) not in (None, "default"):
                raise StopStudy("unexpected_pricing")
            calls = [v for v in response.output if v.type == "function_call"]
            if response.status != "completed" or len(calls) != 1:
                rec["status"] = "incomplete"
                break
            call = calls[0]
            args = json.loads(call.arguments)
            if call.name == "submit":
                rec["answer"] = args
                rec["status"] = "submitted"
                break
            if call.name != "report":
                raise StopStudy("unknown_tool")
            before = time.monotonic()
            result, events = perform(engine, arm, data["data"], args)
            rec["calls"].append(
                dict(
                    tool=call.name,
                    call_id=call.call_id,
                    arguments=args,
                    result=result,
                    audit=events,
                    ms=round(1000 * (time.monotonic() - before)),
                )
            )
            save()
            msgs.extend(response.output)
            msgs.append(
                dict(
                    type="function_call_output",
                    call_id=call.call_id,
                    output=service.packed(result),
                )
            )
        else:
            rec["status"] = "round_limit"
    except StopStudy as err:
        rec["status"] = str(err)
        raise
    except Exception as err:
        rec["status"] = "harness_failure"
        rec["fault"] = type(err).__name__
        raise
    finally:
        rec["ms"] = round(1000 * (time.monotonic() - start))
        save()
        rec["grade"] = graded(rec["answer"], rec["calls"], data)
        save()
    return rec


def gate():
    design = load(RUN / "design.json")
    require(
        design["kit"] == tree(ROOT) and design["fixtures"] == tree(RUN / "sealed"),
        "source drift",
    )
    require(
        design["budget_nano"] == CAP
        and MODEL == "gpt-6-luna"
        and EFFORT == "low"
        and charge(1000000, 0) == 100000000
        and charge(0, 1000000) == 500000000
        and charge(1000000, 0, 1000000) == 10000000
        and RESERVE == 28300000,
        "rate drift",
    )
    engines = {}
    for key in design["original"]:
        base = RUN / "checkpoints" / key
        for stage in ["B", "C", "integration-check", "rollback"]:
            results = load(base / stage / "grades.json")
            require(
                len(results["regression"]) == 30
                and all(results["regression"].values()),
                "regression",
            )
            if stage != "B":
                require(all(all(g.values()) for g in results.values()), "failed gate")
            if stage in ("C", "B"):
                require(
                    len(results) == 5
                    and tree(base / stage / "src")
                    == load(base / stage / "log.json")["code"],
                    "checkpoint drift",
                )
        require(tree(base / "restored") == design["original"][key], "rollback drift")
        engines[key] = backend(base / "C/src")
    require(len(engines) == 12, "missing release")
    return engines


def run():
    from openai import OpenAI

    require(sys.argv[1:] == ["--approved-usd", "0.55"], "Use exact authorized cap")
    engines = gate()
    cases = {c["code"]: c for c in load(RUN / "sealed/private-key.json")}
    order = list(schedule(cases))
    require(len(order) == len(set(order)) == 144, "schedule drift")
    labels = ORDER.copy()
    random.SystemRandom().shuffle(labels)
    lookup = dict(zip(labels, ["A", "B"]))
    folder = RUN / "live"
    budget = Budget(CAP)
    with OpenAI(
        base_url="https://api.openai.com/v1", max_retries=0, timeout=90.0
    ) as client:
        folder.mkdir(exist_ok=False)
        write(
            folder / "manifest.json",
            dict(
                aliases=lookup,
                order=order,
                cap=CAP,
                started=stamp(),
                model=MODEL,
                effort=EFFORT,
                prompt=TEXT,
                tools=TOOLS,
                snapshot=sha(RUN / "sealed/private-key.json"),
                releases={k: tree(RUN / "checkpoints" / k / "C/src") for k in engines},
            ),
        )
        status = "interrupted"
        n = 0
        try:
            for key, rep, arm in order:
                attempt(
                    client,
                    budget,
                    folder,
                    cases[key],
                    rep,
                    arm,
                    lookup[arm],
                    engines[key.split("-")[0] + "-" + arm],
                )
                n += 1
            status = "complete"
        except StopStudy as exc:
            status = str(exc)
        finally:
            summary = dict(
                status=status,
                completed=n,
                usd_known=budget.used / NANO,
                finished=stamp(),
            )
            write(folder / "summary.json", summary)
            print(summary)
        if status != "complete":
            raise SystemExit(1)


if __name__ == "__main__":
    run()
