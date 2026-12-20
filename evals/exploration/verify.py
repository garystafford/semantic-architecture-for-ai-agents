"""Verify study 3 from the original evidence. Offline only. Run from the project root."""

import sys, random, hashlib
from cases import create, read, sha, Path, verify, answer, perturb, HERE
from analyze import audit
from diagnostic import expand
from agent import grade
from engine import check_parity
from report.render import render
from tempfile import TemporaryDirectory


def inventory(run):
    return {
        str(p.relative_to(run)): sha(p)
        for p in sorted(run.rglob("*"))
        if p.is_file() and p != run / "checksums.json"
    }


def main(run, seal):
    if not seal:
        assert read(run / "checksums.json") == inventory(run)
    cases, rows = audit(run, False)
    print("Audited", len(rows), "executions, including token charges and permissions")
    d = read(run / "bank.json")
    pack = read(run / "questions.json")
    assert create(d, random.Random(read(run / "seed.json")["seed"])) == pack
    verify(run, pack)
    answers = read(run / "diagnostics/keys.json")
    for key, expected in answers.items():
        k, variant = key.split("-")
        c = cases[k]
        alt = (expand if variant == "gain" else perturb)(d, c)
        assert alt == read(run / "diagnostics" / (key + ".json"))
        ids, m, value = answer(alt, c["plan"])
        assert expected == dict(ids=ids, measure=m, value=value)
        assert value != c["value"]
    print("Verified", len(answers), "changed snapshots and answer sets")
    results = run / "results"
    replay = read(results / "replays.json")
    summary = read(results / "summary.json")
    for a in ["sql", "guided", "sparql"]:
        for k in ["all", "novel", "simple", "unsupported", "restricted"]:
            selected = {
                n: r
                for n, r in rows.items()
                if r["arm"] == a and (k == "all" or cases[r["key"]]["kind"] == k)
            }
            matches = [name for name, r in selected.items() if r["grade"]["passed"]]
            total = summary[a][k]
            assert len(selected) == total["n"] and len(matches) == total["passed"]
            stable = [
                name
                for name in matches
                if all(
                    replay.get(name, {}).get(world, {}).get("correct")
                    for world in ("base", "loss", "gain")
                )
            ]
            assert len(stable) == total["robust"]
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        for name in ["summary.json", "replays.json", "example.json"]:
            (folder / name).write_bytes((results / name).read_bytes())
        render(run, folder)
        assert sha(folder / "index.html") == sha(results / "index.html")
    if seal:
        import json

        with (run / "checksums.json").open("x") as f:
            json.dump(inventory(run), f, indent=2, sort_keys=True)
    print("Verified scores and reproducible HTML. Artifacts:", len(inventory(run)))


if __name__ == "__main__":
    main(Path(sys.argv[1]), "--seal" in sys.argv)
