"""Offline cross-check of the two restricted request streams. Never mounted in FastAPI."""

import gzip
import json
from collections import Counter
from datetime import date

from esi.harbor.book_source import TABLES, ensure
from esi.harbor.full_source import FULL, fingerprint, hashed
from esi.harbor.source import DAY, canonical, sha


def trace(folder, event, control):
    path = folder / event["evidence"]
    ensure(sha(path) == event["evidence_sha256"], "Evidence hash mismatch")
    money = Counter()
    records = Counter()
    membership = {}
    status = {}
    hashes = []
    allocations = []
    account_count = 0
    with gzip.open(path, "rt") as f:
        for line in f:
            kind, r = json.loads(line)
            records[kind] += 1
            if kind == "paths":
                root, paths = r
                ensure(root in paths, "Missing root")
                for party, alternatives in paths.items():
                    ensure(
                        party not in membership and alternatives,
                        "Missing or repeated entity",
                    )
                    membership[party] = root
            elif kind == "classification":
                root, d = r
                loc = d["registration"]["code"] in {
                    "GB",
                    "CH",
                    "DE",
                    "ES",
                    "FR",
                    "IE",
                    "NL",
                }
                manufacturing = 10 <= int(d["activity"]["code"]) <= 33
                grade = None
                if not d["review_issue"]:
                    (review,) = d["selected_reviews"]
                    age = (
                        date.fromisoformat(DAY)
                        - date.fromisoformat(review["effective"])
                    ).days
                    ensure(
                        0 <= age <= 365 and review["status"] == "active",
                        "Invalid fresh review",
                    )
                    grade = review["grade"] in {"BB", "B", "CCC"}
                bucket = (
                    "ineligible"
                    if False in (loc, manufacturing, grade)
                    else "unknown"
                    if grade is None
                    else "eligible"
                )
                ensure(
                    bucket == d["status"] and root not in status,
                    "Classification mismatch",
                )
                status[root] = bucket
            elif kind == "contribution":
                parts = r["components"]
                root = membership.get(r["party"])
                bucket = status.get(root, "unknown")
                ensure(
                    r["root"] == root
                    and r["classification"] == bucket
                    and r["as_of"] == DAY,
                    "Attribution mismatch",
                )
                hashes.append(hashed([r["table"], r["instrument"], parts, r["party"]]))
                allocations.append(hashed([r["table"], r["instrument"], root, bucket]))
                if r["table"] == "lines":
                    accounts = r["observations"]["accounts"]
                    account_count += len(accounts)
                    ensure(
                        sum(a["usd"] for a in accounts) == parts["drawn"],
                        "Account leg mismatch",
                    )
                money[bucket] += sum(parts.values())
    output = event["output"]
    ensure(
        len(membership) + len(event["quarantined"]) == event["parties"],
        "Incomplete paths",
    )
    ensure(
        Counter(status.values()) == Counter(output["root_counts"]), "Unbalanced roots"
    )
    ensure(
        records["decision"] == sum(event["identities"].values()), "Missing decisions"
    )
    ensure(
        records["ratings"]
        == records["review_events"]
        == next(
            n["fingerprint"]["count"]
            for n in event["native"]
            if n["table"].endswith("_ratings")
        ),
        "Missing reviews",
    )
    ensure(account_count == control["active"]["accounts"], "Missing account")
    ensure(
        money == Counter(output["known_usd"])
        and sum(money.values()) == control["book_usd"],
        "Book mismatch",
    )
    actual = fingerprint(hashes)
    ensure(
        actual == control["instrument_digest"],
        "Independent per-instrument reconciliation failed",
    )
    return {
        "counts": records,
        "instruments": actual,
        "allocations": fingerprint(allocations),
        "known_usd": money,
        "accounts": account_count,
    }


def reconcile(work):
    control = json.loads((work.parent / "independent.json").read_text())
    folder = work / "audit"
    current = json.loads((work / "current").read_text())["id"]
    checks = {}
    denied = Counter()
    rejected = Counter()
    for p in folder.glob("*.json"):
        r = json.loads(p.read_text())
        ensure(r["release"] == current, "Mixed audit")
        transport = r["transport"]
        if r["outcome"] == "denied":
            ensure(
                not r.get("native")
                and not r.get("sparql")
                and not r.get("output")
                and not r.get("evidence"),
                "Denied access leaked data",
            )
            if r["operation"] == "authenticate":
                ensure(
                    transport == "MCP"
                    and not {"caller", "parameters", "interaction"} & r.keys(),
                    "Authentication leaked request context",
                )
                denied["MCP_authenticate"] += 1
            elif r["operation"] == "analyze_portfolio":
                denied[transport] += 1
                rejected[transport, r.get("caller")] += 1
            continue
        if r["operation"] != "analyze_portfolio":
            continue
        ensure(
            r["outcome"] == "permitted"
            and r["caller"] == "portfolio"
            and transport not in checks,
            "Unexpected portfolio access",
        )
        expected = json.loads((work / (transport + ".json")).read_text())["output"]
        ensure(
            expected == r["output"] and r["request"] == expected["evidence_ref"],
            "Output evidence mismatch",
        )
        ensure(
            {n["table"]: n["system"] for n in r["native"]}
            == {"e3_" + FULL + "_" + k: v for k, v in TABLES.items()},
            "Missing native read",
        )
        ensure(
            {q["dataset"] for q in r["sparql"]} == {"book", "membership"}
            and all(q["count"] for q in r["sparql"]),
            "Missing graph evidence",
        )
        checks[transport] = trace(folder, r, control)
    # The fully denied MCP caller cannot reach the tool. Two Meridian checks
    # and one portfolio check each produce a body-free authentication denial.
    ensure(
        denied == {"REST": 6, "MCP": 5, "MCP_authenticate": 3},
        "Missing or unexpected denials",
    )
    for transport in ("REST", "MCP"):
        ensure(
            all(
                rejected[transport, role] == 1
                for role in ("analyst", "summary", "reviewer")
            )
            and rejected[transport, "portfolio"] == 2,
            "Unexpected authorization scope",
        )
    ensure(rejected["REST", None] == 1, "Missing unauthenticated REST denial")
    ensure(
        checks.keys() == {"REST", "MCP"} and checks["REST"] == checks["MCP"],
        "Transport difference",
    )
    (work / "reconciliation.json").write_text(
        canonical({"denied": denied, "checks": checks, "release": current})
    )
