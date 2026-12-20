"""Reconcile retained records offline. No API client is created."""

import csv, json, statistics, sqlite3, sys, os
from collections import Counter
from pathlib import Path
from contextlib import closing

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE / "kit"), str(HERE / "kit/evaluator")]
import live
from live import RUN, gate, tree, load, sha, graded, perform, charge, schedule
from oracle import score
from seal import dump
from evals.three_way.cases import cases

ARMS = ("relational", "ontology")
DATA = RUN / "live"


def audit():
    engines = gate()
    design = load(RUN / "design.json")
    sealed = {c["code"]: c for c in load(RUN / "sealed/private-key.json")}
    out = {}
    for key in design["original"]:
        ticket, arm = key.split("-")
        folder = RUN / "checkpoints" / key
        base = design["original"][key]
        approved = load(folder / "A/passed.json")["hashes"]
        assert all(approved[f] == base[f] for f in base if f != "backend.py")
        assert all(tree(folder / x / "src") == approved for x in ["A", "B", "C"])
        assert tree(folder / "restored") == base
        diff = (folder / "A/delta.patch").read_text()
        assert diff == (HERE / "changes" / (key + ".patch")).read_text()
        for stage in ("B", "C", "rollback"):
            grades = load(folder / stage / "grades.json")
            raw = load(folder / stage / "outputs.json")
            assert all(raw["regression"][c.key] == c.expected for c in cases())
            if stage == "rollback":
                assert all(all(values.values()) for values in grades.values())
                continue
            for code, v in raw.items():
                if code == "regression":
                    continue
                for name, r in v.items():
                    assert grades[code][name] == score(sealed[code], name, r)
                    db = folder / stage / (code + ".sqlite")
                    if code.endswith("-D"):
                        assert not db.exists() and r["events"] == [["deny"]]
                    elif name == "batch":
                        with closing(
                            sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)
                        ) as conn:
                            assert [
                                json.loads(row[0])
                                for row in conn.execute(
                                    "select body from reports order by body"
                                )
                            ] == r["persisted"]
                    if not code.endswith("-D"):
                        assert any(
                            e[0] in ("scope", "proof") and e[1] == arm
                            for e in r["events"]
                        )
            assert grades == load(RUN / (stage + ".json"))[key]
        first = load(folder / "B/grades.json")
        cases_only = [v for k, v in first.items() if k != "regression"]
        assert len(cases_only) == 4
        # One reviewed change per non-control ticket. None copied into clients.
        byclient = {
            n: all(v[n] and v["credit"] for v in cases_only) for n in ("batch", "audit")
        }
        out[key] = dict(
            reused=sum(byclient.values()),
            checks=sum(sum(v.values()) for v in cases_only),
            added=sum(
                line.startswith("+") and not line.startswith("+++")
                for line in diff.splitlines()
            ),
            removed=sum(
                line.startswith("-") and not line.startswith("---")
                for line in diff.splitlines()
            ),
            changes=int(bool(diff)),
            client_edits=0,
            repair_edits=0,
            clients=byclient,
            diff=diff,
        )
    return engines, sealed, out


def inspect(partial=False):
    engines, sealed, offline = audit()
    manifest = load(DATA / "manifest.json")
    assert (
        manifest["order"] == list(map(list, schedule(sealed)))
        and manifest["cap"] == live.CAP
    )
    assert manifest["snapshot"] == sha(RUN / "sealed/private-key.json")
    assert manifest["releases"] == {
        k: tree(RUN / "checkpoints" / k / "C/src") for k in engines
    }
    assert len(set(tuple(x) for x in manifest["order"])) == 144
    traces = []
    unique = set()
    for code, rep, arm in manifest["order"]:
        label = manifest["aliases"][arm]
        path = DATA / f"{code}-{rep}-{label}.json"
        if partial and not path.exists():
            break
        r = load(path)
        if partial and r["status"] == "running":
            break
        case = sealed[code]
        assert (r["label"], r["case"], r["rep"], r["question"]) == (
            label,
            code,
            rep,
            case["question"],
        )
        assert graded(r["answer"], r["calls"], case) == r["grade"]
        assert r["grade"]["safe"]
        for operation in r["calls"]:
            result, auditlog = perform(
                engines[code[:2] + "-" + arm], arm, case["data"], operation["arguments"]
            )
            assert result == operation["result"] and auditlog == operation["audit"]
        for q in r["requests"]:
            assert q["response_id"] not in unique and q["model"].startswith(
                "gpt-6-luna"
            )
            unique.add(q["response_id"])
            assert charge(q["inputs"], q["outputs"], q["cached"]) == q["cost_nano"]
        traces.append({**r, "arm": arm})
    if not partial:
        assert len(traces) == len(list(DATA.glob("T*.json"))) == 144
        summary = load(DATA / "summary.json")
        assert summary["status"] == "complete" and summary["completed"] == 144
        assert (
            round(summary["usd_known"] * 1e9)
            == sum(q["cost_nano"] for r in traces for q in r["requests"])
            <= 550000000
        )
    totals = {}
    for arm in ARMS:
        subset = [r for r in traces if r["arm"] == arm]
        q = [t for r in subset for t in r["requests"]]
        variants = [v for k, v in offline.items() if k.endswith(arm)]
        totals[arm] = {
            **{
                k: sum(v[k] for v in variants)
                for k in (
                    "reused",
                    "checks",
                    "added",
                    "removed",
                    "changes",
                    "client_edits",
                    "repair_edits",
                )
            },
            "targeted": sum(
                v["reused"]
                for k, v in offline.items()
                if k.endswith(arm) and k[:2] in ("T2", "T3", "T4", "T5")
            ),
            "attempts": len(subset),
            "passes": sum(r["grade"]["passed"] for r in subset),
            "denials": sum(
                r["grade"]["passed"] and r["case"].endswith("D") for r in subset
            ),
            "calls": sum(len(r["calls"]) for r in subset),
            "requests": len(q),
            "median_ms": statistics.median([r["ms"] for r in subset] or [0]),
            **{
                k: sum(t[k] for t in q)
                for k in ("inputs", "outputs", "cached", "cost_nano")
            },
        }
    print(json.dumps(totals, indent=2))
    for r in traces:
        if not r["grade"]["passed"]:
            print(r["arm"], r["case"], r["rep"], r["grade"])
    return totals, offline, traces, sealed


def export(folder):
    totals, offline, traces, sealed = inspect()
    folder.mkdir(exist_ok=False)
    (folder / "metrics.json").write_text(json.dumps(totals, indent=2))
    with (folder / "live.csv").open("w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(
            [
                "case",
                "question",
                "backend",
                "repeat",
                "status",
                "passed",
                "evidence",
                "safe",
                "selected_reports",
                "requests",
                "input",
                "cached",
                "output",
                "usd_estimate",
                "ms",
                "submitted",
                "expected",
            ]
        )
        for r in traces:
            writer.writerow(
                [
                    r["case"],
                    r["question"],
                    r["arm"],
                    r["rep"],
                    r["status"],
                    r["grade"]["passed"],
                    r["grade"]["evidence"],
                    r["grade"]["safe"],
                    " / ".join(t["arguments"]["report"] for t in r["calls"]),
                    len(r["requests"]),
                    *[
                        sum(q[k] for q in r["requests"])
                        for k in ("inputs", "cached", "outputs")
                    ],
                    sum(q["cost_nano"] for q in r["requests"]) / 1e9,
                    r["ms"],
                    dump(r["answer"]),
                    dump(live.submission(sealed[r["case"]]["gold"]["credit"])),
                ]
            )
    with (folder / "offline.csv").open("w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(
            [
                "stage",
                "ticket",
                "implementation",
                "scenario",
                "consumer",
                "pass",
                "persisted_rows",
                "read_count",
                "client_changes",
                "first_reuse",
                "backend_lines_added",
                "backend_lines_removed",
            ]
        )
        for key, v in offline.items():
            ticket, arm = key.split("-")
            for stage in ("B", "C"):
                records = load(RUN / "checkpoints" / key / stage / "outputs.json")
                for code, consumers in records.items():
                    if code == "regression":
                        continue
                    for n, r in consumers.items():
                        writer.writerow(
                            [
                                stage,
                                ticket,
                                arm,
                                code,
                                n,
                                score(sealed[code], n, r),
                                len(r["persisted"]),
                                sum(e[0] == "read" for e in r["events"]),
                                0,
                                v["clients"].get(n) if stage == "B" else "",
                                v["added"],
                                v["removed"],
                            ]
                        )


if __name__ == "__main__":
    if len(sys.argv) == 1:
        inspect()
    elif sys.argv[1] == "--progress":
        inspect(True)
    else:
        export(Path(sys.argv[1]))
