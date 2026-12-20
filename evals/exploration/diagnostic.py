"""Additional offline sensitivity checks. Never counted as fresh model executions."""

import time, copy, json, random, statistics, sys, hashlib
from pathlib import Path
from cases import answer, qualify, index, refs, perturb, FILTERS, TARGETS, walk
from agent import read, write, sha, ARMS
from engine import Query, handle, check_parity


def expand(d, case):
    # Append one new controlled subsidiary with its own qualifying instruments.
    # New IDs are isolated to this counterfactual. Current ratings stay unique per party.
    p = case["plan"]
    rel = index(d)
    hits = [
        u for u in sorted(qualify(d, rel, p)) if walk(rel, {u}, TARGETS[p["target"]][0])
    ]
    start = hits[0]
    nodes = d["nodes"].copy()
    links = d["links"].copy()

    def fresh(k):
        return (
            k[0] + hashlib.sha256((k + case["key"]).encode()).hexdigest()[:16].upper()
        )

    nodes[fresh(start)] = {**nodes[start], "label": "Separate Services NV"}
    links.append([p["root"], "direct", fresh(start), fresh("E" + start)])
    todo = [start]
    seen = set()
    while todo:
        current = todo.pop()
        if current in seen:
            continue
        seen.add(current)
        for a, t, b, ref in d["links"]:
            if a != current or t in ("direct", "minority", "limit"):
                continue
            nodes[fresh(b)] = nodes[b]
            links.append([fresh(a), t, fresh(b), fresh(ref)])
            todo.append(b)
    return {**d, "nodes": nodes, "links": links}


def do(run):
    d = read(run / "bank.json")
    pack = read(run / "questions.json")
    dst = run / "diagnostics"
    dst.mkdir(exist_ok=False)
    counter = {}
    for c in pack:
        if c["status"] != "answer":
            continue
        for kind in (["loss", "gain"] if c["kind"] == "novel" else ["loss"]):
            v = expand(d, c) if kind == "gain" else perturb(d, c)
            ids, m, value = answer(v, c["plan"])
            assert value != c["value"] and (kind != "gain" or value > c["value"])
            key = c["key"] + "-" + kind
            check_parity(v)
            for lang in ["sql", "sparql"]:
                q = Query(v, lang)
                r = handle(q, c["reference"][lang])
                assert sorted(row[0] for row in r["rows"]) == ids
                if lang == "sql":
                    q.db.close()
            write(dst / (key + ".json"), v)
            counter[key] = dict(ids=ids, measure=m, value=value)
    write(dst / "keys.json", counter)
    # Local engine microbenchmark. Fixed evaluator queries only. Excludes graph load.
    engines = {k: Query(d, k) for k in ["sql", "sparql"]}
    runs = []
    rng = random.Random(77007)
    plans = [c for c in pack if c["kind"] == "novel"]
    for rep in range(6):
        rng.shuffle(plans)
        for n, c in enumerate(plans):
            order = ["sql", "sparql"]
            if (rep + n) % 2:
                order.reverse()
            for k in order:
                start = time.perf_counter_ns()
                r = handle(engines[k], c["reference"][k])
                ns = time.perf_counter_ns() - start
                assert sorted(i[0] for i in r["rows"]) == c["ids"]
                if rep:
                    runs.append(dict(case=c["key"], lang=k, rep=rep, ns=ns))
    write(dst / "timings.json", runs)
    print(
        len(counter),
        "changed worlds",
        len(runs),
        "timings",
        {
            k: statistics.median(t["ns"] for t in runs if t["lang"] == k) / 1e6
            for k in engines
        },
    )


if __name__ == "__main__":
    do(Path(sys.argv[1]))
