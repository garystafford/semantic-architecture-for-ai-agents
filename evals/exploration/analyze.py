"""Study 3. Audit and score saved traces only. No API calls or database credentials."""

import csv, statistics, sys, random, json, itertools
from pathlib import Path
from contextlib import closing
from concurrent.futures import ThreadPoolExecutor
from collections import defaultdict, Counter
from cases import HERE, read, write, hashes, sha, ARMS, order, Local
from agent import grade, charge, MODEL, CAP, MAX_ROUNDS, instructions, TOOLS


def cited(r):
    n = (r["answer"] or {}).get("evidence", 0)
    if 1 <= n <= len(r["calls"]):
        return r["calls"][n - 1]


def audit(run, preview):
    live = run / "live"
    frozen = read(run / "freeze.json")
    assert (
        hashes(HERE) == frozen["code"]
        and sha(HERE.parent / "README.md") == frozen["design"]
    )
    assert (
        frozen["prompts"] == {a: instructions(a) for a in ARMS}
        and frozen["tools"] == TOOLS
    )
    assert frozen["inputs"] == sha(run / "verified.json") == sha(run / "bank.json")
    gate = read(run / "qualified.json")
    assert (
        gate["passed"]
        and gate["pack"] == sha(run / "questions.json")
        and gate["freeze"] == sha(run / "freeze.json")
    )
    assert gate["evaluator"] == sha(HERE.parent / "cases.py") and gate["test"] == sha(
        HERE.parent / "qualify.py"
    )
    cases = {c["key"]: c for c in read(run / "questions.json")}
    manifest = read(live / "manifest.json")
    assert manifest["order"] == list(order(cases)) and gate == manifest["gate"]
    assert frozen["time"] < gate["time"] < manifest["started"]
    records = {}
    usage = {}
    for k, rep, a in manifest["order"]:
        name = f"{k}-{rep}-{a}"
        path = live / (name + ".json")
        if preview and not path.exists():
            continue
        r = read(path)
        if preview and r["status"] == "running":
            continue
        c = cases[k]
        assert [r["key"], r["rep"], r["arm"], r["question"]] == [
            k,
            rep,
            a,
            c["question"],
        ]
        assert r["grade"] == grade(c, r["answer"], r["calls"])
        assert len(r["requests"]) <= MAX_ROUNDS
        assert r["status"] in ("round_limit", "submitted", "incomplete")
        assert all(
            (x["result"] == {"denied": True}) == c["restricted"] for x in r["calls"]
        )
        for t in r["requests"]:
            assert t["response_id"] not in usage and t["model"].startswith(MODEL)
            assert charge(t["inputs"], t["outputs"], t["cached"]) == t["cost_nano"]
            usage[t["response_id"]] = t["cost_nano"]
        records[name] = r
    if not preview:
        summary = read(live / "summary.json")
        assert (
            summary["status"] == "complete"
            and summary["held_nano"] == 0
            and summary["known_nano"] == sum(usage.values()) <= CAP
        )
        assert len(records) == len(list(live.glob("Q*.json"))) == 270
    return cases, records


def replay(run, cases, records):
    keys = read(run / "diagnostics" / "keys.json")
    assert len(keys) == 42
    jobs = defaultdict(list)
    for name, r in records.items():
        c = cases[r["key"]]
        if c["status"] != "answer" or not cited(r):
            continue
        for variant in (
            ["base", "loss", "gain"] if c["kind"] == "novel" else ["base", "loss"]
        ):
            world = "base" if variant == "base" else r["key"] + "-" + variant
            jobs[world, "sparql" if r["arm"] == "sparql" else "sql"].append(
                (name, variant)
            )

    def batch(item):
        (world, lang), tasks = item
        path = (
            run / "bank.json"
            if world == "base"
            else run / "diagnostics" / (world + ".json")
        )
        with closing(Local(path, lang)) as e:
            out = []
            for name, variant in tasks:
                r = records[name]
                call = cited(r)
                key = cases[r["key"]] if variant == "base" else keys[world]
                result = e.execute(call["args"], False)
                ok = result.get("value") == key["value"] and (
                    call["args"]["measure"] == "scalar"
                    or (
                        result.get("ids") == key["ids"]
                        and call["args"]["measure"] == key["measure"]
                    )
                )
                if variant == "base" and "value" in call["result"]:
                    assert result == call["result"], (name, result, call)
                out.append(
                    (
                        name,
                        variant,
                        dict(
                            correct=ok,
                            observed=result,
                            expected=key["value"],
                            ids=key["ids"],
                        ),
                    )
                )
            return out

    result = defaultdict(dict)
    with ThreadPoolExecutor(max_workers=3) as pool:
        for batch_results in pool.map(batch, jobs.items()):
            for name, var, d in batch_results:
                result[name][var] = d
    return dict(result)


def row(name, r, c, replays):
    calls = r["calls"]
    q = r["requests"]
    evidence = cited(r)
    replayed = replays.get(name, {})
    initial = calls[0]["result"] if calls else {}
    return dict(
        trace=name,
        key=c["key"],
        kind=c["kind"],
        arm=r["arm"],
        rep=r["rep"],
        status=r["status"],
        expected=c["value"],
        submitted=(r["answer"] or {}).get("value"),
        **r["grade"],
        query_count=len(calls),
        first_error="error" in initial,
        errors=sum("error" in x["result"] for x in calls),
        timeouts=sum("timed out" in x["result"].get("error", "") for x in calls),
        first_correct=c["status"] == "answer" and initial.get("value") == c["value"],
        cited_ids=bool(evidence and "ids" in evidence["result"]),
        scalar=bool(evidence and evidence["args"]["measure"] == "scalar"),
        requests=len(q),
        inputs=sum(x["inputs"] for x in q),
        outputs=sum(x["outputs"] for x in q),
        cached=sum(x["cached"] for x in q),
        cost_nano=sum(x["cost_nano"] for x in q),
        ms=r["ms"],
        **{v: replayed.get(v, {}).get("correct") for v in ["base", "loss", "gain"]},
    )


def totals(rows):
    out = {
        k: sum(t[k] or 0 for t in rows)
        for k in (
            "exact",
            "passed",
            "first_error",
            "errors",
            "timeouts",
            "first_correct",
            "ids_and_measure",
            "cited_ids",
            "scalar",
            "requests",
            "query_count",
            "inputs",
            "outputs",
            "cached",
            "cost_nano",
        )
    }
    out.update(
        n=len(rows),
        median_ms=statistics.median(t["ms"] for t in rows) if rows else None,
        corrected=sum(t["first_error"] and t["passed"] for t in rows),
        multiple=sum(t["query_count"] > 1 for t in rows),
        recovered=sum(
            t["kind"] in ("novel", "simple") and not t["first_correct"] and t["passed"]
            for t in rows
        ),
        statuses=dict(Counter(t["status"] for t in rows)),
    )
    for v in ("base", "loss", "gain"):
        out[v] = sum(t["passed"] and bool(t[v]) for t in rows)
    out["robust"] = sum(
        all(t[k] for k in ["passed", "base", "loss", "gain"]) for t in rows
    )
    return out


def paired(rows, a, b, metric):
    rng = random.Random(80421)
    d = {
        (t["key"], t["rep"], t["arm"]): int(t[metric])
        for t in rows
        if t["kind"] == "novel"
    }
    keys = sorted({k for k, r, t in d})
    diff = [[d[k, r, b] - d[k, r, a] for r in [1, 2, 3]] for k in keys]
    x = [sum(v) for v in diff]
    pct = lambda z: round(100 * sum(z) / (3 * len(z)), 2)
    samples = sorted(pct(rng.choices(x, k=len(x))) for _ in range(5000))

    def wlt(z):
        return dict(
            wins=sum(u > 0 for u in z), losses=sum(u < 0 for u in z), ties=z.count(0)
        )

    return dict(
        delta_pp=pct(x),
        interval=[samples[125], samples[4874]],
        runs=wlt(sum(diff, [])),
        questions=wlt(x),
    )


def main(run, dst, preview=False):
    c, r = audit(run, preview)
    replays = replay(run, c, r)
    rows = [row(n, t, c[t["key"]], replays) for n, t in sorted(r.items())]
    for t in rows:
        t["robust"] = all(t[k] for k in ["passed", "base", "loss", "gain"])
    results = {
        a: {
            k: totals(
                [
                    t
                    for t in rows
                    if (a == "total" or a == t["arm"])
                    and (k == "all" or t["kind"] == k)
                ]
            )
            for k in ["novel", "simple", "unsupported", "restricted", "all"]
        }
        for a in ARMS + ["total"]
    }
    timings = read(run / "diagnostics" / "timings.json")
    assert len(timings) == 180
    results["median_query_ms"] = {
        a: statistics.median(t["ns"] for t in timings if t["lang"] == a) / 1e6
        for a in ["sql", "sparql"]
    }
    if not preview:
        results["paired"] = {
            a + "_to_" + b: {m: paired(rows, a, b, m) for m in ["passed", "robust"]}
            for a, b in itertools.combinations(ARMS, 2)
        }
    dst.mkdir(exist_ok=False)
    write(dst / "summary.json", results)
    write(dst / "replays.json", replays)
    with (dst / "executions.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print(results["total"]["all"], results.get("paired", {}))


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]), "--preview" in sys.argv)
