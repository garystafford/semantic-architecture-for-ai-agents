"""Offline verification of the private traces. Export only aggregate, non-identifying data."""

import json
from collections import Counter

from demo.harbor_agent import require
from esi.harbor.source import digest, sha
from scripts.phase8 import CACHED, CAP, CASES, INPUT, OUTPUT, plan
from scripts.phase8_checks import RELEASE, ROOT, read, validate_group, verify


def lines(path):
    return [json.loads(s) for s in path.read_text().splitlines()]


def source_summary(e):
    return {
        "operation": e["operation"],
        "interface": e["transport"],
        "system_rows": [
            {
                "system": n["system"],
                "table": n["table"],
                "rows": len(n["rows"]) if "rows" in n else n["fingerprint"]["count"],
                "field": n.get("field"),
            }
            for n in e.get("native", [])
        ],
        "rechecks": [
            {"table": n["table"], "count": n["count"]}
            for n in e.get("version_checks", [])
        ],
        "graph_queries": [
            {
                "endpoint": q["dataset"],
                "rows": len(q["results"]) if "results" in q else q["count"],
            }
            for q in e.get("sparql", [])
        ],
    }


def local_evidence(folder):
    events = [read(p) for p in (folder / "audit").glob("*.json")]
    denials = [e for e in events if e["outcome"] == "denied"]
    require(
        len(events) == 22
        and len(denials) == 4
        and all(e["release"] == RELEASE for e in events),
        "Missing control evidence",
    )
    require(
        all(not {"native", "sparql", "output", "evidence"} & e.keys() for e in denials),
        "Denied operation read data",
    )
    results = []
    for role in ("analyst", "summary"):
        for transport in ("REST", "MCP"):
            (analysis,) = [
                e
                for e in events
                if e.get("caller") == role
                and e["operation"] == "analyze_exposure"
                and e["transport"] == transport
            ]
            evidence = validate_group(analysis)
            matched = sorted(
                [e for e in events if e.get("interaction") == analysis["interaction"]],
                key=lambda e: e["at"],
            )
            require(
                [e["operation"] for e in matched]
                == ["access", "find_entities", "analyze_exposure"]
                + (["project_credit"] if role == "analyst" else [])
                + ["confirm"],
                "Incorrect operations",
            )
            require(
                matched[-1]["confirmed"] == analysis["request"]
                and matched[-1]["output"] == analysis["output"],
                "Missing confirmation",
            )
            if role == "summary":
                require(
                    set(analysis["output"]) == {"total_usd", "status", "evidence_ref"}
                    and all(set(v) == {"entity_id"} for v in matched[1]["output"]),
                    "Aggregate disclosure",
                )
            else:
                require(
                    analysis["output"]["limit_breach_usd"] == 72_000_000
                    and matched[-2]["output"]["projected_excess_usd"] == 22_000_000,
                    "Analyst mismatch",
                )
            results.append(
                {
                    "role": role,
                    "interface": transport,
                    "operation_sequence": [e["operation"] for e in matched],
                    "business_evidence": source_summary(analysis),
                    "contributions": evidence["contributions"],
                }
            )
    return {
        "mode": "local no-model checks",
        "release": RELEASE,
        "plan": digest(plan()),
        "denials": sorted([[e["transport"], e["operation"]] for e in denials]),
        "checks": results,
        "events": len(events),
        "paid_calls": 0,
    }


def receipt():
    work = ROOT / "preflight-1"
    complete = read(work / "complete.json")
    require(
        read(work / "contract.json") == plan() == read(ROOT / "freeze.json"),
        "Plan drift",
    )
    ledger = lines(work / "usage.jsonl")
    require(len(ledger) == complete["requests"] * 2, "Unsettled usage")
    total = upper = 0
    counts = Counter()
    for i in range(0, len(ledger), 2):
        reservation, usage = ledger[i : i + 2]
        require(
            reservation["prior"] == upper
            and upper + reservation["reservation"] <= CAP
            and reservation["request"] == usage["request"] == i // 2 + 1
            and reservation["case"] == usage["case"],
            "Invalid reservation",
        )
        total += (
            (usage["input"] - usage["cached"]) * INPUT
            + usage["cached"] * CACHED
            + usage["output"] * OUTPUT
        )
        upper += usage["input"] * INPUT + usage["output"] * OUTPUT
        counts.update({k: usage[k] for k in ("input", "cached", "output")})
    require(
        complete["estimated_nanodollars"]
        == total
        <= upper
        == complete["uncached_upper"]
        <= CAP,
        "Cost mismatch",
    )
    observations = []
    for role, transport in CASES:
        folder = work / (role + "-" + transport)
        events = lines(folder / "host.jsonl")
        audit = sorted(
            [read(p) for p in (folder / "audit").glob("*.json")], key=lambda r: r["at"]
        )
        require(all(e["release"] == RELEASE for e in audit), "Wrong deployment")
        verified = read(folder / "verified.json")
        require(
            verify(folder, audit, role, transport, audit[0]["interaction"], events)
            == verified["checks"],
            "Missing audit evidence",
        )
        model = lines(folder / "model.jsonl")
        requests = [r for r in model if "request" in r]
        replies = [r for r in model if "id" in r]
        calls = [c for r in replies for c in r["calls"]]
        inputs = [
            m
            for m in requests[-1]["request"]["input"]
            if m.get("type") == "function_call_output"
        ]
        results = [r for r in events if r["type"] == "result"]
        require(
            len(requests) == len(replies) == 1 + len(calls)
            and replies[-1]["model_text"],
            "Incomplete model trace",
        )
        for call, output, item in zip(calls, inputs, results, strict=True):
            require(
                call["call_id"] == output["call_id"]
                and call["name"] == item["name"]
                and json.loads(output["output"]) == item["result"],
                "Tool evidence gap",
            )
        require(events[-1]["text"] == verified["answer"], "Host answer mismatch")
        observations.append(
            {
                "role": role,
                "interface": transport,
                "requests": len(requests),
                "calls": [c["name"] for c in calls],
                "seconds": round(verified["seconds"], 3),
                "operations": [source_summary(e) for e in audit],
                "trace_digests": {
                    p.name: sha(p)
                    for p in (
                        folder / "model.jsonl",
                        folder / "host.jsonl",
                        folder / "verified.json",
                    )
                },
            }
        )
    require(
        sum(v["requests"] for v in observations) == complete["requests"],
        "Request count mismatch",
    )
    return {
        "mode": "unscored live agent preflight",
        "plan": digest(plan()),
        "release": RELEASE,
        "model": plan()["model"],
        "tokens": dict(counts),
        "requests": complete["requests"],
        "estimated_usd": total / 1e9,
        "uncached_upper_usd": upper / 1e9,
        "observations": observations,
    }


if __name__ == "__main__":
    print(json.dumps(receipt(), indent=2, sort_keys=True))
