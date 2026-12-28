"""Reconcile every original scenario, answer, channel and trace. Fail on incomplete coverage."""

import argparse
import csv
import json
import os
from collections import Counter
from pathlib import Path

from esi.integrity import sha
from scripts.portfolio_ai import boundary, live
from scripts.portfolio_controls import BUNDLE, read, root
from scripts.portfolio_verify import inspect

CHANNELS = ("REST", "MCP")


def pairs(cases):
    return {f"{key}.{channel}" for key in cases for channel in CHANNELS}


def exact(keys, wanted):
    actual = set(keys)
    assert actual == wanted, (
        len(actual),
        sorted(wanted - actual),
        sorted(actual - wanted),
    )


def browser(folder, questions):
    results = read(folder / "results.json")
    tickets = {}
    bundles = (
        {"credit2_scopes", "credit2_newscope"}
        if "U2.rollover.REST" in results
        else {BUNDLE}
    )
    valid_manifests = {manifest(b) for b in bundles}
    seen = set()
    for p in (folder / "host").glob("*.json"):
        event = read(p)
        if event["action"] == "ask" and event["raw_model_outputs"]:
            issued = event["trace"][0]["response"]["release_id"]
            assert issued in valid_manifests
            seen.add(issued)
            tickets[event["display"].get("ticket")] = event
    assert seen == valid_manifests
    for key, status in results.items():
        case, channel = key.rsplit(".", 1)
        q = questions[case]
        receipt = read(folder / f"{key}.json")
        assert (
            status == "passed" and "failure" not in receipt and not receipt["errors"]
        ), key
        role = q.get("mcp_role", q["role"]) if channel == "MCP" else q["role"]
        question = (
            q.get("mcp_question", q["question"]) if channel == "MCP" else q["question"]
        )
        assert (receipt["case"], receipt["ch"], receipt["role"]) == (
            case,
            channel,
            role,
        ), key
        requests = [
            e["request"]
            for e in receipt["events"]
            if e["request"]["channel"] == channel
        ]
        asks = [e for e in requests if e["op"] == "ask"]
        assert requests
        if q.get("blocked"):
            assert not asks and not receipt.get("ask"), key
            yield key, ("access blocked", folder.name)
            continue
        ticket = receipt["ask"]["ticket"]
        trace = tickets[ticket]
        assert asks[0]["args"]["question"] == question, key
        assert trace["channel"] == channel and trace["request"]["question"] == question
        assert trace["request"]["day"] == q["day"]
        assert (
            trace["request"]["release"]
            == read(folder / "questions.json")[case]["release"]
        )
        assert any(
            t["operation"] == "query"
            and t["channel"] == channel
            and t["response"].get("ticket") == ticket
            for t in trace["trace"]
        ), key
        yield key, ("browser passed", folder.name)


def manifest(bundle):
    return sha(root() / "bundles" / bundle / "manifest.json")


def gates(folder, expected, reason):
    for f in folder.glob("*.*.*.json"):
        r = read(f)
        assert r["case"] + "." + r["channel"] == f.stem and r["passed"]
        assert r["manifest"] == expected
        assert r["trace"][-1]["response"] == {"error": "Access denied"}
        assert all(t["channel"] == r["channel"] for t in r["trace"])
        if reason == "bad data rejected":
            assert r["issued"] != r["changed"] and r["reason"]
        yield f.stem, (reason, folder.name)


def score(base, mode, folders, expected, cases, attempts):
    results = {}
    for name in folders:
        folder = base / name
        assert folder.is_dir(), name
        for key, status, error in inspect(folder, mode):
            attempts.append([mode, name, key, status, error])
            results[key] = (status, name)
            if error:
                continue
            r = read(folder / (key + ".json"))
            assert r["manifest"] == expected and r["case"] + "." + r["channel"] == key
    for k, q in cases.items():
        if not all(f"{k}.{ch}" in results for ch in CHANNELS):
            continue
        a, b = [results[f"{k}.{ch}"] for ch in CHANNELS]
        if "failed" in (a[0], b[0]):
            continue
        assert a[0] == b[0], (k, a, b)
        left, right = [
            read(base / name / f"{k}.{ch}.json")
            for (_, name), ch in zip([a, b], CHANNELS)
        ]
        want = (live if mode == "live" else boundary)(k, q)
        if not left["request"] == right["request"] == want:
            for ch in CHANNELS:
                key = f"{k}.{ch}"
                name = results[key][1]
                results[key] = ("failed", name)
                attempts.append([mode, name, key, "failed", "wrong subject or request"])
            continue
        assert left["ask"].get("plan") == right["ask"].get("plan"), k
        assert left.get("rows") == right.get("rows"), k
    return results


def export(base, name, rows):
    with (base / name).open("w", newline="") as f:
        csv.writer(f).writerows(rows)


def observed(base, data, key):
    """Include an inspectable result without copying session IDs or query tickets."""
    if key not in data:
        return ""
    state, folder = data[key]
    item = read(base / folder / f"{key}.json")
    if state == "bad data rejected":
        return item["reason"]
    if state == "access blocked":
        return "Access denied"
    if state == "withheld":
        return item["state"]["error"]
    if state == "clarified":
        return item["ask"]["clarification"]
    if state == "browser passed":
        return "Browser assertions passed"
    if not item["rows"]:
        return "No rows"
    if len(item["rows"]) > 1:
        return f"{len(item['rows'])} rows verified"
    return json.dumps(item["rows"][0], ensure_ascii=False, sort_keys=True)


def run(args):
    if not __debug__:
        raise RuntimeError("Run verification with Python assertions enabled")
    base = args.folder
    q = read(root() / "full3/questions.json")
    assert len(q) == 231
    ui = {k for k in q if k.startswith("U")}
    blocked = {k for k, v in q.items() if v.get("blocked")}
    invalid = {k for k, v in q.items() if not v["release"]}
    permission = blocked - invalid - ui
    cases = {k: v for k, v in q.items() if k not in blocked | ui}
    corporate = {k: v for k, v in cases.items() if not k.startswith("R")}
    assert (len(cases), len(corporate), len(ui), len(blocked)) == (172, 151, 34, 27)
    installed, isolated = manifest(BUNDLE), manifest("credit2_boundary")
    controls = {}
    for folder in args.browser:
        for key, outcome in browser(base / folder, q):
            assert key not in controls
            controls[key] = outcome
    exact(controls, pairs(ui))
    bad = dict(gates(base / args.invalid, installed, "bad data rejected"))
    denied = dict(gates(base / args.denied, isolated, "access blocked"))
    exact(bad, pairs(invalid))
    exact(denied, pairs(permission))
    attempts = []
    tests = score(base, "boundary", args.boundary, isolated, cases, attempts)
    direct = score(base, "live", args.live, installed, corporate, attempts)
    export(
        base,
        "attempts.csv",
        [["population", "run", "case and channel", "result", "diagnostic"], *attempts],
    )
    final = controls | bad | denied | tests
    for mode, results in [("direct", direct), ("scenario", final)]:
        print(mode, Counter(v[0] for v in results.values()))
        for key, (state, name) in results.items():
            if state == "failed":
                print(
                    name,
                    key,
                    next(r[-1] for r in reversed(attempts) if r[1:3] == [name, key]),
                )
    exact(tests, pairs(cases))
    exact(direct, pairs(corporate))
    exact(final, pairs(q))
    assert not any(v[0] == "failed" for v in [*direct.values(), *final.values()])
    lines = [
        [
            "Scenario",
            "Original question",
            "Role",
            "Alternate MCP question",
            "Alternate MCP role",
            "AI used",
            "Test data",
            "REST",
            "MCP",
            "Full portfolio REST",
            "Full portfolio MCP",
            "Full portfolio question",
            "Selected identifiers",
            "Scenario result",
            "Full portfolio result",
            "Scenario evidence",
            "Full portfolio evidence",
        ]
    ]
    for k, v in q.items():
        if k in invalid:
            basis = "Damaged copy of bank records"
        elif k in permission:
            basis = "Restricted test population"
        elif k in ui:
            basis = (
                "Portfolio subset"
                if k.startswith("U2.") or k == "U1.summary"
                else (
                    "Full portfolio and successor"
                    if k == "U4.rollover"
                    else "Full portfolio"
                )
            )
        elif k in corporate:
            basis = "Corporate boundary case plus full portfolio"
        else:
            basis = "Separate retail population"
        dr = live(k, v) if k in corporate else {}
        keys = [k + "." + ch for ch in CHANNELS]

        def paths(data, keys=keys):
            return " | ".join(
                f"{data[key][1]}/{key}.json" for key in keys if key in data
            )

        lines.append(
            [
                k,
                v["question"],
                v["role"],
                v.get("mcp_question", ""),
                v.get("mcp_role", ""),
                "no" if k in blocked else "yes",
                basis,
                *(final[key][0] for key in keys),
                *(direct.get(key, [""])[0] for key in keys),
                dr.get("question", ""),
                " ".join(dr.get("subjects", [])),
                observed(base, final, keys[0]),
                observed(base, direct, keys[0]),
                paths(final),
                paths(direct),
            ]
        )
    export(base, "scenarios.csv", lines)
    summary = {
        "cases": len(q),
        "model": len(q) - len(blocked),
        "blocked_before_model": len(blocked),
        "channels": CHANNELS,
        "gross_usd": 54938327539,
        "source_manifest": installed,
        "boundary_manifest": isolated,
        "scenario_results": Counter(v[0] for v in final.values()),
        "additional_portfolio_results": Counter(v[0] for v in direct.values()),
        "data": Counter(row[6] for row in lines[1:]),
        "evidence": vars(args),
    }
    if (base / "usage.sqlite").is_file():
        from scripts.portfolio_sol import reconcile

        summary["hosted_usage"] = reconcile(base, final, direct, blocked)
    (base / "report.json").write_text(json.dumps(summary, indent=2, default=str) + "\n")


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    for name in ("browser", "boundary", "live"):
        parser.add_argument("--" + name, nargs="+", required=True)
    for name in ("invalid", "denied"):
        parser.add_argument("--" + name, required=True)
    run(parser.parse_args())
