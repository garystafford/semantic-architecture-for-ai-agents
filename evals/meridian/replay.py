"""Grade saved Meridian events with Python alone or as a local Promptfoo provider."""

import json
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
TRACES = HERE / "fixtures"
QUESTIONS = json.loads((HERE / "cases.json").read_text())
PARENT = "https://example.org/esi/instance/entity/K41C2E6C503760455"
LIMIT = "L5DCCFD070625628D"
ASSETS = {"P9174DB9E5C801617", "PE7B79E266C0CBD46"}
CONTROL = {"E206A87F371FA753B", "E15558860C7A37AF4", "E3303DD8BA6A55ED6"}


def amounts(text):
    """Recognize whole dollars and values like $22M or $22 million."""
    return {
        int(value.replace(",", "")) * (1_000_000 if unit else 1)
        for value, unit in re.findall(
            r"(?:\$|USD\s*)\s*([\d,]+)\s*(million\b|m\b)?", text, re.IGNORECASE
        )
    }


def grade(case, trace):
    errors = []

    def check(ok, message):
        if not ok:
            errors.append(message)

    check(
        trace["case"] == case and trace["question"] == QUESTIONS[case],
        "Question mismatch",
    )
    events = trace["events"]
    check(events[-1]["type"] == "answer", "Missing final answer")
    if errors:
        return errors
    answer = events[-1]
    text = answer["text"]
    found = False
    report = proposal = pending = None
    ids = set()
    for event in events:
        if event["type"] == "call":
            check(
                not pending and event["call_id"] not in ids,
                "Overlapping or duplicate call",
            )
            ids.add(event["call_id"])
            pending = event
        elif event["type"] == "result":
            if not pending or any(
                event[k] != pending[k] for k in ("call_id", "name", "round")
            ):
                return ["Unpaired tool result"]
            args, result = pending["arguments"], event["result"]
            pending = None
            if "error" in result:
                return ["Tool error"]
            if event["name"] == "find_entities":
                found |= any(
                    m["country"] == "GB" and m["entity_id"] == PARENT for m in result
                )
            elif event["name"] == "analyze_exposure":
                check(
                    found and args["group_id"] == PARENT, "Wrong or unresolved parent"
                )
                check(
                    args["collateral_haircut_pct"]
                    == (30 if case == "collateral" else 0),
                    "Wrong haircut",
                )
                report = result
            elif event["name"] == "project_credit":
                check(
                    case == "proposal"
                    and report
                    and args
                    == {
                        "group_id": PARENT,
                        "additional_usd": 50_000_000,
                        "proposed_limit_usd": 350_000_000,
                    },
                    "Unexpected projection or inputs",
                )
                proposal = result
            else:
                errors.append("Unknown tool")
    check(pending is None, "Missing tool result")
    if not report:
        return errors + ["Missing analysis"]
    check(
        {r["system"] for r in report["table_reads"] if r["calls"] > 0}
        == {"kyc", "core", "lending", "trading", "risk"},
        "Missing database reads",
    )
    check(
        report["status"] == "resolved_scope" and report["as_of"] == "2025-12-31",
        "Incomplete or changed snapshot",
    )
    check(
        report["exposure_usd"]["gross_commitment_exposure"] == 322_000_000
        and report["risk_limit_usd"] == 250_000_000
        and report["limit_breach_usd"] == 72_000_000,
        "Wrong base amounts",
    )
    if case == "control":
        expected = {
            "Meridian Components": 50_000_000,
            "Meridian Freight Services": 27_000_000,
        }
        indirect = {
            row["name"]: row["total_usd"]
            for row in report["by_company"]
            if row["control"] == "indirect"
        }
        check(
            indirect == expected and report["indirect_usage_usd"] == 77_000_000,
            "Wrong indirect scope",
        )
        check(
            all(name in text for name in [*expected, "Meridian Logistics"]),
            "Missing control path names",
        )
        required = CONTROL | {LIMIT}
        millions = {50, 27, 322, 250, 72}
    elif case == "proposal":
        check(
            proposal
            and proposal["projected_usage_usd"] == 372_000_000
            and proposal["projected_excess_usd"] == 22_000_000
            and proposal["projected_excess_under_approved_limit_usd"] == 122_000_000,
            "Wrong or missing projection",
        )
        required = {LIMIT}
        millions = {372, 22, 350, 250}
    else:
        check(
            report["unique_collateral_usd"] == 100_000_000
            and report["stressed_collateral_usd"] == 70_000_000
            and set(report["shared_collateral_within_group"]) == ASSETS,
            "Wrong collateral",
        )
        check(
            "30%" in text and "once" in text.lower(),
            "Missing haircut or deduplication explanation",
        )
        required = ASSETS
        millions = {100, 70}
    check(
        {m * 1_000_000 for m in millions} <= amounts(text),
        "Missing expected dollar amounts",
    )
    cited = set(re.findall(r"\b[A-Z][A-F0-9]{16}\b", text))
    check(required <= cited, "Missing required references")
    check(
        not answer["unverified_ids"] and cited <= {e["id"] for e in report["evidence"]},
        "Unsupported citation",
    )
    return errors


def call_api(prompt, options=None, context=None):
    case = prompt.strip()
    if case not in QUESTIONS:
        raise ValueError("Unknown case")
    data = json.loads((TRACES / f"{case}.json").read_text())
    return {
        "output": {
            "answer": data["events"][-1].get("text", ""),
            "errors": grade(case, data),
        }
    }


if __name__ == "__main__":
    failed = False
    for name in QUESTIONS:
        issues = call_api(name)["output"]["errors"]
        print(name, issues or "PASS")
        failed |= bool(issues)
    raise SystemExit(int(failed))
