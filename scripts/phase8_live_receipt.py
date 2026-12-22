"""Reconcile the six hosted interactions across both settled ledgers, offline."""

import json
import re
from collections import Counter
from datetime import datetime
from pathlib import Path

from demo.harbor_agent import render_portfolio, require
from esi.harbor.portfolio import SEGMENT
from esi.harbor.source import DAY, digest, sha
from scripts.phase8 import CAP, CASES, QUESTIONS, plan
from scripts.phase8_checks import RELEASE, ROOT, read, verify
from scripts.phase8_receipt import lines, source_summary
from scripts.phase8_reconcile import (
    analyst_checks,
    evidence,
    ledger_totals,
    model_loop,
    prior_case,
)


def aggregate_chain(folder, transport, audit, host, model):
    # The aggregate host masks provider IDs as round numbers and removes
    # arguments. Check these redactions and match provider IDs privately.
    linked = []
    for item in host:
        if item["type"] in ("call", "result"):
            step = item["round"]
            require(
                item["call_id"] == str(step) and item.get("arguments", {}) == {},
                "Aggregate host disclosure",
            )
            item = {**item, "call_id": model[step * 2 - 1]["calls"][0]["call_id"]}
        linked.append(item)
    calls = model_loop(model, linked)
    reference = audit[-1]["confirmed"]
    summary = {
        "status": "resolved_scope",
        "total_usd": 322000000,
        "evidence_ref": reference,
    }
    require(
        [e["transport"] for e in audit] == ["REST", transport, transport, "REST"]
        and json.loads(calls[0]["arguments"])
        == {"query": audit[1]["query"]}
        == {"query": "authorized group"}
        and len(audit[1]["output"]) == 1
        and set(audit[1]["output"][0]) == {"entity_id"}
        and json.loads(calls[1]["arguments"])
        == {"group_id": audit[1]["output"][0]["entity_id"], "collateral_haircut_pct": 0}
        and audit[2]["haircut"] == 0
        and audit[2]["output"] == summary
        and host[-1]["text"] == "$322,000,000 USD · resolved_scope · " + reference
        and all(
            s in model[-1]["model_text"]
            for s in ("322,000,000", "resolved_scope", reference)
        )
        and not re.search(
            r"Meridian|K[A-F0-9]{16}|by_company|control_sources|limit_breach|source_id",
            json.dumps(model),
        ),
        "Aggregate scope mismatch",
    )
    return verify(folder, audit, "aggregate", transport, audit[0]["interaction"], host)


def inspect_case(folder, verified, role, transport, usage):
    audit, host, model = evidence(folder)
    record = read(verified)
    principal = "summary" if role == "aggregate" else role
    require(
        all(
            e["release"] == RELEASE
            and e["caller"] == principal
            and e["interaction"] == audit[0]["interaction"]
            and e["grant"] == audit[0]["grant"]
            for e in audit
        )
        and record["answer"] == host[-1]["text"]
        and record["role"] == role
        and record["transport"] == transport,
        "Unexpected grant or answer",
    )
    tools = {
        "analyst": ["find_entities", "analyze_exposure", "project_credit"],
        "aggregate": ["find_entities", "analyze_exposure"],
        "portfolio": ["analyze_portfolio"],
    }[role]
    for r in model[::2]:
        request = r["request"]
        require(
            request["input"][0] == {"role": "user", "content": QUESTIONS[role]}
            and [v["name"] for v in request["tools"]] == tools
            and request["parallel_tool_calls"] is False
            and request["store"] is False
            and request["reasoning"] == {"effort": "low"}
            and request["max_output_tokens"] == 2200,
            "Request drift",
        )
    counts = Counter()
    for reply, row in zip(model[1::2], usage, strict=True):
        require(
            row["case"] == folder.name
            and row["input"] == reply["input_tokens"]
            and row["output"] == reply["output_tokens"],
            "Usage mismatch",
        )
        counts.update({k: row[k] for k in ("input", "cached", "output")})
    text = model[-1]["model_text"]
    details = {}
    if role == "analyst":
        require(
            analyst_checks(folder, transport, audit, host, model) == record,
            "Analyst receipt mismatch",
        )
        group = audit[-3]["output"]
        limit = audit[-3]["active_policies"][0]["policy_id"]
        cited = set(re.findall(r"\b[A-Z][A-F0-9]{16}\b", text))
        controls = {v["source_id"] for v in group["control_sources"]}
        parties = {v["kyc_id"] for v in group["by_company"]}
        require(
            len(controls) == 4
            and (controls | {limit}) <= cited <= (controls | {limit} | parties)
            and limit in record["answer"]
            and group["indirect_usage_usd"] == 77000000,
            "Unverified source citation",
        )
        details = {
            "lookup_hits": record["lookup_hits"],
            "lookup_queries": [r["query"] for r in audit if "query" in r],
            "model_source_citations": len(cited),
            "limit_record_cited": True,
            "contributions": record["checks"]["contributions"],
            "exposure_usd": group["exposure_usd"],
            "indirect_usage_usd": group["indirect_usage_usd"],
            "approved_limit_usd": group["risk_limit_usd"],
            "excess_usd": group["limit_breach_usd"],
            "proposal_usd": {
                k: audit[-2]["output"][k]
                for k in (
                    "projected_usage_usd",
                    "comparison_limit_usd",
                    "projected_excess_usd",
                )
            },
        }
    elif role == "aggregate":
        require(
            aggregate_chain(folder, transport, audit, host, model) == record["checks"],
            "Aggregate receipt mismatch",
        )
        details = {
            "contributions": record["checks"]["contributions"],
            "fields": sorted(audit[2]["output"]),
            "total_usd": audit[2]["output"]["total_usd"],
            "status": audit[2]["output"]["status"],
        }
    else:
        (call,) = model_loop(model, host)
        (sent,) = [e["result"] for e in host if e["type"] == "result"]
        (invocation,) = [e for e in host if e["type"] == "call"]
        require(
            json.loads(call["arguments"])
            == invocation["arguments"]
            == audit[0]["parameters"]
            == {"as_of": DAY, "segment": SEGMENT}
            and render_portfolio(sent) == record["answer"]
            and set(sent)
            == {
                "as_of",
                "book_usd",
                "eligible_usd",
                "evidence_ref",
                "known_components_usd",
                "known_usd",
                "release",
                "root_counts",
                "share_pct",
                "snapshot",
                "status",
                "unallocated_usd",
            }
            and sent["snapshot"] == "hc_full1"
            and sent["release"] == RELEASE
            and not audit[0]["output"]["missing_amounts"]
            and sum(sent["known_components_usd"].values()) == sent["book_usd"]
            and sent["share_pct"] is sent["eligible_usd"] is None
            and sent["status"] == "incomplete"
            and sum(sent["known_usd"].values()) == sent["book_usd"]
            and sum(sent["unallocated_usd"].values()) == sent["known_usd"]["unknown"],
            "Incomplete portfolio evidence",
        )
        require(
            verify(folder, audit, role, transport, audit[0]["interaction"], host)
            == record["checks"],
            "Book receipt mismatch",
        )
        details = {
            k: sent[k]
            for k in (
                "as_of",
                "book_usd",
                "known_components_usd",
                "known_usd",
                "root_counts",
                "unallocated_usd",
                "eligible_usd",
                "share_pct",
                "status",
            )
        }
        details.update(
            parties=audit[0]["parties"],
            control_edges=audit[0]["edges"],
            inferred_pairs=audit[0]["inferred_pairs"],
            excluded_contracts=len(audit[0]["excluded_contracts"]),
            missing_amounts=audit[0]["output"]["missing_amounts"],
            graph_digest=audit[0]["graph_id"],
            index_digest=audit[0]["index_hash"],
            instruments=record["checks"]["counts"]["contribution"],
            account_legs=record["checks"]["accounts"],
            inventory_digest=digest(record["checks"]["instruments"]),
            allocation_digest=digest(record["checks"]["allocations"]),
        )
    elapsed = (
        datetime.fromisoformat(host[-1]["at"]) - datetime.fromisoformat(host[0]["at"])
    ).total_seconds()
    return {
        "role": role,
        "interface": transport,
        "requests": len(usage),
        "tokens": dict(counts),
        "estimated_usd": sum(r["estimated_nanodollars"] for r in usage) / 1e9,
        "calls": [r["name"] for r in host if r["type"] == "call"],
        "host_event_span_seconds": round(elapsed, 3),
        "tool_ms": [r["ms"] for r in host if r["type"] == "result"],
        "operations": [source_summary(e) for e in audit],
        "result": details,
        "trace_digests": {
            "model": sha(folder / "model.jsonl"),
            "host": sha(folder / "host.jsonl"),
            "service": digest(audit),
            "receipt": sha(verified),
        },
    }


def receipt():
    _, outstanding, used, estimate, settled = prior_case(ROOT)
    previous = ROOT / "preflight-2"
    work = ROOT / "finish-2"
    complete = read(work / "complete.json")
    checkpoint = read(work / "continuation.json")
    require(
        read(work / "contract.json") == plan()
        and checkpoint["carried_upper"] == used
        and checkpoint["carried_estimate"] == estimate
        and checkpoint["settled_requests"] == settled
        and checkpoint["remaining_cases"] == [list(c) for c in CASES[1:]]
        and all(
            sha(Path("scripts") / f) == v for f, v in checkpoint["helpers"].items()
        ),
        "Checkpoint drift",
    )
    ledger = lines(previous / "usage.jsonl") + lines(work / "usage.jsonl")
    upper, cost = ledger_totals(ledger, outstanding)
    require(
        complete
        == {
            "release": RELEASE,
            "requests": len(ledger) // 2,
            "estimated_nanodollars": cost,
            "uncached_upper": upper - outstanding,
            "with_prior_reservation": upper,
        }
        and upper <= CAP,
        "Cost mismatch",
    )
    rows = ledger[1::2]
    counts = Counter()
    for row in rows:
        counts.update({k: row[k] for k in ("input", "cached", "output")})
    observations = []
    interactions = set()
    provider_ids = set()
    for i, (role, transport) in enumerate(CASES):
        name = role + "-" + transport
        folder = (work if i else previous) / name
        verified = folder / "verified.json" if i else work / "analyst-REST.json"
        audit, _, model = evidence(folder)
        interactions.add(audit[0]["interaction"])
        provider_ids.update(r["id"] for r in model[1::2])
        observations.append(
            inspect_case(
                folder,
                verified,
                role,
                transport,
                [r for r in rows if r["case"] == name],
            )
        )
    require(
        [v["case"] for v in rows]
        == [
            e["role"] + "-" + e["interface"]
            for e in observations
            for _ in range(e["requests"])
        ]
        and len(interactions) == len(CASES)
        and len(provider_ids) == len(rows)
        and observations[-1]["result"] == observations[-2]["result"],
        "Case order or portfolio mismatch",
    )
    return {
        "evidence_version": "harbor-v1.4-phase8-1.1",
        "mode": "unscored hosted agent preflight",
        "frozen_files": plan()["files"],
        "continuation_files": checkpoint["helpers"],
        "exporter": sha(Path(__file__)),
        "ledger_digests": {
            path.name: sha(path / "usage.jsonl")
            for path in (ROOT / "preflight-1", previous, work)
        },
        "plan": digest(plan()),
        "release": RELEASE,
        "model": plan()["model"],
        "completed_interactions": len(observations),
        "completed_requests": len(rows),
        "business_calls": sum(len(e["calls"]) for e in observations),
        "service_events": sum(len(e["operations"]) for e in observations),
        "tokens": dict(counts),
        "estimated_usd": cost / 1e9,
        "uncached_upper_usd": (upper - outstanding) / 1e9,
        "unsettled_reservation_usd": outstanding / 1e9,
        "upper_with_reservation_usd": upper / 1e9,
        "ceiling_usd": CAP / 1e9,
        "prior_rejected_requests": 1,
        "prior_status": read(ROOT / "preflight-1" / "stopped.json")["code"],
        "verifier_stops": [
            read(p)["reason"]
            for p in (
                previous / "stopped.json",
                work / "analyst-MCP" / "verifier-stop.json",
            )
        ],
        "observations": observations,
    }


if __name__ == "__main__":
    print(json.dumps(receipt(), sort_keys=True, indent=2))
