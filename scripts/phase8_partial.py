"""Export the stopped attempt and independent local service checks separately."""

import json

from demo.harbor_agent import require
from esi.harbor.source import digest
from scripts.phase8 import plan
from scripts.phase8_checks import RELEASE, ROOT, read, verify
from scripts.phase8_receipt import lines, local_evidence, source_summary


def partial():
    work = ROOT / "preflight-1"
    contract = read(work / "contract.json")
    require(contract == plan() == read(ROOT / "freeze.json"), "Contract mismatch")
    stopped = read(work / "stopped.json")
    require(
        stopped["code"] == "credit_balance_exhausted"
        and stopped["status"] == 429
        and stopped["unsettled"],
        "Different stop",
    )
    (reservation,) = lines(work / "usage.jsonl")
    require(
        reservation["request"] == 1 and reservation["prior"] == 0, "Unexpected usage"
    )
    attempt = work / "analyst-REST"
    (message,) = lines(attempt / "model.jsonl")
    (host,) = lines(attempt / "host.jsonl")
    (access,) = [read(p) for p in (attempt / "audit").glob("*.json")]
    require(
        access["operation"] == "access"
        and access["release"] == RELEASE
        and not access.get("native")
        and not access.get("sparql"),
        "Unexpected access",
    )
    require(
        host["type"] == "request"
        and message["request"]["input"]
        == [{"role": "user", "content": contract["questions"]["analyst"]}],
        "Unexpected model input",
    )
    local = local_evidence(ROOT / "local-18554")
    book = []
    for transport in ["REST", "MCP"]:
        folder = ROOT / "local-portfolio-34069" / transport
        (event,) = [read(p) for p in (folder / "audit").glob("*.json")]
        output = read(folder / "output.json")
        require(
            event["release"] == RELEASE and event["caller"] == "portfolio",
            "Release mismatch",
        )
        result = verify(
            folder,
            [event],
            "portfolio",
            transport,
            event["interaction"],
            [{"type": "result", "name": "analyze_portfolio", "result": output}],
        )
        saved = read(folder / "checked.json")
        require(
            saved["checks"] == result and saved["model_calls"] == 0,
            "Local result drift",
        )
        book.append(
            {
                "transport": transport,
                "seconds": round(saved["seconds"], 3),
                "inventory": result["instruments"],
                "allocation": result["allocations"],
                "account_legs": result["accounts"],
                "source_operations": len(event["native"]),
                "systems": sorted({r["system"] for r in event["native"]}),
                "graph_queries": source_summary(event)["graph_queries"],
                "withheld": output["share_pct"] is None
                and output["eligible_usd"] is None,
                "known_usd": output["known_usd"],
                "book_usd": output["book_usd"],
            }
        )
    return {
        "release": RELEASE,
        "plan": digest(contract),
        "local_groups": local,
        "local_portfolio": book,
        "model_preflight": {
            "question": reservation["case"],
            "model": message["request"]["model"],
            "provider_attempts": 1,
            "completed_interactions": 0,
            "planned_interactions": len(contract["cases"]),
            "remaining_unattempted": len(contract["cases"]) - 1,
            "local_access_check": access["outcome"],
            "model_tool_calls": 0,
            "hosted_answers": 0,
            "error": stopped["code"],
            "http": stopped["status"],
            "usage": None,
            "confirmed_charge_usd": None,
            "reserved_usd": reservation["reservation"] / 1e9,
            "approved_limit_usd": contract["max_nanodollars"] / 1e9,
            "retried": False,
        },
    }


if __name__ == "__main__":
    print(json.dumps(partial(), sort_keys=True, indent=2))
