"""Local source and disclosure checks outside the model and both service images."""

import json
import re
import secrets
import subprocess
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import httpx

from demo.harbor_agent import URL, Group, connection, require
from esi.agent import LoopError
from esi.harbor.release import implementation
from esi.harbor.source import canonical, digest
from scripts.full_audit import trace

BASE = Path("output/phase7")
HOME = Path("output/milestone-b")
ROOT = Path("output/phase8")
RELEASE = "2ffc10e58aa266c3d3284f03dfa8a27dd18a3afd5854a74453cf86b12ab71724"
CONTAINER = "harbor-v14-local-semantic-1"


def now():
    return datetime.now(timezone.utc).isoformat()


def read(p):
    return json.loads(p.read_text())


def write(p, data):
    with p.open("x") as f:
        f.write(canonical(data))


def headers(role):
    return {
        "x-service-key": (HOME / "service").read_text().strip(),
        "authorization": "Bearer "
        + read(HOME / "tokens.json")["summary" if role == "aggregate" else role],
        "x-interaction": secrets.token_urlsafe(24),
    }


def docker(*args):
    return subprocess.run(
        ["docker", *args], check=True, capture_output=True, text=True
    ).stdout


def check_release():
    w = BASE / (BASE / "active").read_text().strip()
    bundle = read(w / (RELEASE + ".json"))
    require(
        read(w / "current")["id"] == digest(bundle) == RELEASE
        and implementation() == bundle["implementation"],
        "Release mismatch",
    )
    for service in ("semantic", "ontology"):
        c = "harbor-v14-local-" + service + "-1"
        require(
            docker("inspect", "--format", "{{.Config.Image}}", c).strip()
            == "harbor-book-" + service + ":" + RELEASE,
            "Wrong image",
        )
        mounts = json.loads(docker("inspect", "--format", "{{json .Mounts}}", c))
        require(
            mounts == read(w / ("MCP-" + service + ".json")),
            "Unexpected service mounts",
        )
    with httpx.Client(trust_env=False, timeout=30) as c:
        require(c.get(URL + "/ready").status_code == 200, "Service unavailable")
    return bundle


def listing():
    return set(docker("exec", CONTAINER, "ls", "-1", "/audit").splitlines())


def collect(folder, before):
    directory = folder / "audit"
    directory.mkdir(mode=0o700)
    for name in sorted(listing() - before):
        require(
            re.fullmatch("[A-Za-z0-9_-]{32}\\.json(l\\.gz)?", name),
            "Unexpected audit entry",
        )
        docker("cp", CONTAINER + ":/audit/" + name, str(directory / name))
    events = sorted([read(p) for p in directory.glob("*.json")], key=lambda r: r["at"])
    require(
        events and all(r["release"] == RELEASE for r in events),
        "Missing or mixed evidence",
    )
    return events


def local(work):
    before = listing()
    try:
        for transport in ("REST", "MCP"):
            with httpx.Client(
                base_url=URL, headers=headers("denied"), trust_env=False, timeout=20
            ) as http:
                blocked = (
                    http.post("/v1/portfolio/analyze", json={})
                    if transport == "REST"
                    else http.post(
                        "/mcp",
                        headers={"accept": "application/json, text/event-stream"},
                        json={
                            "id": 1,
                            "jsonrpc": "2.0",
                            "method": "tools/call",
                            "params": {"name": "analyze_portfolio", "arguments": {}},
                        },
                    )
                )
                require(
                    blocked.status_code == 403
                    and blocked.json() == {"detail": "Access denied"},
                    "Denial not enforced",
                )
            with connection(headers("analyst"), transport) as (http, invoke):
                if invoke:
                    try:
                        invoke("analyze_portfolio", {})
                    except LoopError as e:
                        require(str(e) == "Access denied.", "Wrong denial")
                    else:
                        raise LoopError("Missing MCP denial")
                else:
                    require(
                        http.post("/v1/portfolio/analyze", json={}).status_code == 403,
                        "Missing REST denial",
                    )
            for role in ("analyst", "aggregate"):
                with connection(headers(role), transport) as (http, invoke):
                    bank = Group(http, invoke, role, RELEASE)
                    found = bank.find(
                        "authorized group"
                        if bank.aggregate
                        else "Meridian Global Holdings"
                    )
                    result = bank.analyze(found[0]["entity_id"], 0)
                    if bank.aggregate:
                        require(result["total_usd"] == 322000000, "Summary mismatch")
                    else:
                        require(
                            bank.project(result, 50000000, 350000000)[
                                "projected_excess_usd"
                            ]
                            == 22000000,
                            "Projection mismatch",
                        )
                    bank.confirm(result)
                print("Verified local path", transport, role, flush=True)
    finally:
        events = collect(work, before)
    denied = [r for r in events if r["outcome"] == "denied"]
    require(
        len(denied) == 4
        and all(
            not {"native", "sparql", "output", "evidence"} & r.keys() for r in denied
        ),
        "Denial evidence mismatch",
    )
    write(
        work / "checks.json",
        {
            "release": RELEASE,
            "denied": [[r["transport"], r["operation"]] for r in denied],
            "events": len(events),
            "paid_calls": 0,
        },
    )


def validate_group(e):
    systems = {r["system"] for r in e["native"] if r["rows"]}
    require(systems == {"kyc", "core", "lending", "risk", "trading"}, "Missing source")
    require(
        any(c["table"] == "ownership" for c in e["version_checks"]),
        "Missing ownership recheck",
    )
    require(
        {q["dataset"] for q in e["sparql"]} == {"facts", "control"}
        and len(e["paths"]) == 5,
        "Missing membership",
    )
    totals = Counter()
    companies = Counter()
    seen = set()
    for row in e["contributions"]:
        require(
            row["key"] not in seen and row["kyc"] in e["paths"], "Invalid contribution"
        )
        seen.add(row["key"])
        for part in ("drawn", "undrawn", "derivatives", "guarantees"):
            totals[part] += row.get(part, 0)
            companies[row["kyc"]] += row.get(part, 0)
    require(
        len(seen) == 42
        and totals
        == {
            "drawn": 184200000,
            "undrawn": 72600000,
            "derivatives": 38400000,
            "guarantees": 26800000,
        },
        "Component mismatch",
    )
    require(
        sorted(companies[k] for k, paths in e["paths"].items() if len(paths[0]) == 2)
        == [27000000, 50000000],
        "Missing indirect exposure",
    )
    require(
        len(e["active_policies"]) == 1
        and e["active_policies"][0]["cap_usd"] == 250000000,
        "Limit mismatch",
    )
    return {
        "contributions": len(seen),
        "components": totals,
        "entities": len(companies),
        "policies": len(e["active_policies"]),
    }


def verify(work, events, role, transport, interaction, emitted):
    require(
        all(
            r.get("interaction") == interaction and r["outcome"] == "permitted"
            for r in events
        ),
        "Unmatched request or permission",
    )
    expected = {
        "analyst": ["find_entities", "analyze_exposure", "project_credit"],
        "aggregate": ["find_entities", "analyze_exposure"],
        "portfolio": ["analyze_portfolio"],
    }[role]
    results = [r for r in emitted if r["type"] == "result"]
    business = [e for e in events if e["operation"] not in {"access", "confirm"}]
    require(
        [r["name"] for r in results] == [e["operation"] for e in business] == expected
        and all(e["transport"] == transport for e in business),
        "Unexpected tool loop",
    )
    for r, e in zip(results, business, strict=True):
        require(
            e["output"] == r["result"]
            if role != "portfolio"
            else all(
                e["output"][k] == v
                for k, v in r["result"].items()
                if k != "unallocated_usd"
            )
            and e["output"]["coverage"]["unallocated_usd"]
            == r["result"]["unallocated_usd"],
            "Unverified model input",
        )
    if role == "portfolio":
        event = business[0]
        require(
            len(events) == 1 and event["request"] == event["output"]["evidence_ref"],
            "Wrong portfolio evidence",
        )
        require(
            len(event["native"]) == 22
            and {q["dataset"] for q in event["sparql"]} == {"book", "membership"},
            "Missing portfolio operations",
        )
        meta = read(BASE / "hc_full1" / "manifest.json")
        require(
            {
                n["table"].removeprefix("e3_hc_full1_"): n["fingerprint"]
                for n in event["native"]
            }
            == meta["tables"],
            "Source drift",
        )
        control = read(BASE / "independent.json")
        receipt = trace(work / "audit", event, control)
        phase7 = read(BASE / (BASE / "active").read_text() / "reconciliation.json")
        require(receipt == phase7["checks"][transport], "Portfolio attribution drift")
        return receipt
    require(
        [e["operation"] for e in events] == ["access", *expected, "confirm"]
        and events[-1]["confirmed"] == business[1]["request"]
        and events[-1]["output"] == business[1]["output"],
        "Unconfirmed analysis",
    )
    require(
        business[0]["native"][0]["system"] == "kyc"
        and business[0]["native"][0]["rows"],
        "Missing parent read",
    )
    evidence = validate_group(business[1])
    if role == "analyst":
        report = business[1]["output"]
        proposal = business[2]
        require(
            report["limit_breach_usd"] == 72000000
            and report["exposure_usd"]["gross_commitment_exposure"] == 322000000,
            "Exposure mismatch",
        )
        require(
            proposal["scenario"]["analysis_ref"] == report["analysis_ref"]
            and proposal["output"]["projected_usage_usd"] == 372000000
            and proposal["output"]["projected_excess_usd"] == 22000000
            and proposal["output"]["comparison_limit_usd"] == 350000000,
            "Wrong projection",
        )
    else:
        require(business[1]["output"]["total_usd"] == 322000000, "Invalid summary")
    return evidence


if __name__ == "__main__":
    import os

    os.umask(0o077)
    folder = ROOT / ("local-" + str(os.getpid()))
    folder.mkdir(parents=True)
    print(folder, flush=True)
    check_release()
    local(folder)
