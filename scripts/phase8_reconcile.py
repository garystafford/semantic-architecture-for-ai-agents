"""Additional offline checks for the phase 8 stopped trace. Never calls a service."""

import json
from datetime import datetime
from pathlib import Path

from demo.harbor_agent import require
from esi.harbor.source import sha
from scripts.phase8 import CACHED, CAP, INPUT, MAX_OUTPUT, OUTPUT, RESERVE, SHORT, plan
from scripts.phase8_checks import RELEASE, read, verify
from scripts.phase8_receipt import lines
from scripts.phase8_resume import FROZEN, validate_prior


def evidence(folder):
    audit = sorted(
        [read(p) for p in (folder / "audit").glob("*.json")], key=lambda e: e["at"]
    )
    return audit, lines(folder / "host.jsonl"), lines(folder / "model.jsonl")


def ledger_totals(rows, outstanding):
    upper, cost = outstanding, 0
    require(len(rows) % 2 == 0, "Unsettled usage")
    for i in range(0, len(rows), 2):
        reserve, use = rows[i : i + 2]
        n, c, out = use["input"], use["cached"], use["output"]
        require(
            reserve["prior"] == upper
            and reserve["reservation"] == RESERVE
            and upper + RESERVE <= CAP
            and reserve["case"] == use["case"]
            and reserve["request"] == use["request"] == i // 2 + 1
            and 0 <= c <= n <= SHORT
            and 0 <= out <= MAX_OUTPUT,
            "Invalid reservation",
        )
        price = (n - c) * INPUT + c * CACHED + out * OUTPUT
        cost += price
        upper += n * INPUT + out * OUTPUT
        require(
            price == use["estimated_nanodollars"] and upper == use["cumulative_upper"],
            "Invalid settlement",
        )
    return upper, cost


def model_loop(model, host):
    calls = [r for r in host if r["type"] == "call"]
    results = [r for r in host if r["type"] == "result"]
    require(
        len(model) == 2 * (1 + len(calls))
        and len(calls) == len(results)
        and host[-1]["type"] == "answer"
        and model[-1]["model_text"]
        and not model[-1]["calls"],
        "Missing final response",
    )
    expected = []
    ids = set()
    for i in range(0, len(model), 2):
        req, reply = model[i : i + 2]
        j = i // 2
        require(
            req["round"] == reply["round"] == j + 1
            and reply["status"] == "completed"
            and reply["model"].startswith(plan()["model"])
            and req["request"]["model"] == plan()["model"]
            and reply["service_tier"] in (None, "default"),
            "Incomplete model trace",
        )
        history = [
            v
            for v in req["request"]["input"]
            if v.get("type") in ("function_call", "function_call_output")
        ]
        require(history == expected, "Unmatched model history")
        if j == len(calls):
            break
        (choice,) = reply["calls"]
        call, result = calls[j], results[j]
        cid = choice["call_id"]
        require(
            cid
            and cid not in ids
            and choice["name"] == call["name"] == result["name"]
            and all(v.get("call_id", cid) == cid for v in (call, result)),
            "Unmatched call",
        )
        ids.add(cid)
        expected.append(choice)
        (item,) = [
            v
            for v in model[i + 2]["request"]["input"]
            if v.get("type") == "function_call_output" and v["call_id"] == cid
        ]
        require(json.loads(item["output"]) == result["result"], "Unmatched result")
        expected.append(item)
    return [r["calls"][0] for r in model[1:-1:2]]


def analyst_checks(folder, transport, audit, host, model):
    """Validate the entire sequence, including distinct zero-hit queries before resolution."""
    choices = model_loop(model, host)
    calls = [r for r in host if r["type"] == "call"]
    results = [r for r in host if r["type"] == "result"]
    lookups = len(calls) - 2
    seq = ["find_entities"] * lookups + ["analyze_exposure", "project_credit"]
    require(
        lookups >= 1
        and [e["operation"] for e in audit] == ["access", *seq, "confirm"]
        and [c["name"] for c in choices] == seq
        and [e["transport"] for e in audit] == ["REST", *[transport] * len(seq), "REST"]
        and len({e["request"] for e in audit}) == len(audit)
        and audit[0]["interaction"]
        and all(
            e["interaction"] == audit[0]["interaction"]
            and e["release"] == RELEASE
            and e["caller"] == "analyst"
            and e["outcome"] == "permitted"
            and e["grant"] == audit[0]["grant"]
            for e in audit
        ),
        "Invalid analyst sequence",
    )
    for choice, call, result, event in zip(
        choices, calls, results, audit[1:-1], strict=True
    ):
        require(
            choice["call_id"] == call["call_id"] == result["call_id"]
            and json.loads(choice["arguments"]) == call["arguments"]
            and result["result"] == event["output"],
            "Unmatched analyst trace",
        )
    matched = audit[lookups]
    seen = set()
    for i, event in enumerate(audit[1 : lookups + 1]):
        query = event["query"]
        term = " ".join(query.casefold().split())
        require(
            term
            and term not in seen
            and calls[i]["arguments"] == {"query": query}
            and event["native"] == matched["native"]
            and len(event["native"]) == 1
            and event["native"][0]["system"] == "kyc"
            and len(event["native"][0]["rows"]) == 1
            and (event is matched or event["output"] == []),
            "Invalid lookup recovery",
        )
        seen.add(term)
    analysis, proposal = audit[-3:-1]
    entity = "https://example.org/esi/instance/entity/" + analysis["root"]
    require(
        matched["output"]
        == [{"name": "Meridian Global Holdings", "country": "GB", "entity_id": entity}]
        and calls[-2]["arguments"] == {"group_id": entity, "collateral_haircut_pct": 0}
        and analysis["haircut"] == 0
        and proposal["root"] == analysis["root"]
        and calls[-1]["arguments"]
        == {
            "group_id": entity,
            "additional_usd": 50000000,
            "proposed_limit_usd": 350000000,
        }
        and proposal["scenario"]
        == {
            "analysis_ref": analysis["output"]["analysis_ref"],
            "additional_usd": 50000000,
            "proposed_limit_usd": 350000000,
        }
        and not host[-1]["unverified_ids"],
        "Wrong selection, scenario or citation",
    )
    # The frozen validator accepts a single selection. All misses have already
    # been checked against the model, host, KYC, grant and transport above.
    checks = verify(
        folder,
        [audit[0], *audit[lookups:]],
        "analyst",
        transport,
        audit[0]["interaction"],
        results[lookups - 1 :],
    )
    return {
        "role": "analyst",
        "transport": transport,
        "checks": checks,
        "seconds": (
            datetime.fromisoformat(host[-1]["at"])
            - datetime.fromisoformat(host[0]["at"])
        ).total_seconds(),
        "timing": "first to last host event",
        "answer": host[-1]["text"],
        "lookup_hits": [len(e["output"]) for e in audit[1 : lookups + 1]],
        "validation": "analyst evidence supplement 1",
    }


def prior_case(root):
    outstanding = validate_prior(root)
    work = root / "preflight-2"
    continuation = read(work / "continuation.json")
    stopped = read(work / "stopped.json")
    require(
        continuation["original_plan"] == FROZEN
        and read(work / "contract.json") == plan()
        and continuation["prior_unsettled_nanodollars"] == outstanding
        and continuation["runner"] == sha(Path("scripts/phase8_resume.py"))
        and [p.name for p in work.iterdir() if p.is_dir()] == ["analyst-REST"]
        and stopped["class"] == "LoopError"
        and stopped["reason"] == "Unexpected tool loop"
        and stopped["unsettled"] is False,
        "Unexpected stop",
    )
    folder = work / "analyst-REST"
    audit, host, model = evidence(folder)
    receipt = analyst_checks(folder, "REST", audit, host, model)
    rows = lines(work / "usage.jsonl")
    upper, cost = ledger_totals(rows, outstanding)
    require(
        upper == stopped["reserved_and_used"] == 29454000
        and cost == 853040
        and len(rows) == len(model) == 10
        and receipt["lookup_hits"] == [0, 1]
        and all(
            u["case"] == "analyst-REST"
            and u["input"] == r["input_tokens"]
            and u["output"] == r["output_tokens"]
            for u, r in zip(rows[1::2], model[1::2], strict=True)
        ),
        "Unexpected starting balance",
    )
    return receipt, outstanding, upper, cost, len(rows) // 2
