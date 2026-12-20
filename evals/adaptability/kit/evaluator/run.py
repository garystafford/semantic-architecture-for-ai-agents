"""Offline checkpoints and reproducible qualification. Never sends API requests."""

import os, time, json, sys, hashlib, shutil, subprocess, platform, random, difflib, copy
from pathlib import Path
from importlib.metadata import version
from seal import CLOSE, dump
from oracle import golden, score
from evals.three_way.cases import cases
from evals.three_way.check import PLANS
from evals.three_way.snapshot import digest
from evals.three_way.__main__ import FROZEN
from datetime import datetime, timezone

KIT = Path(__file__).resolve().parents[1]
START = KIT / "start"
RUN = Path(os.environ.get("STUDY_RUN", "run")).resolve()
ORDER = [
    ("T" + str(t), a)
    for i, t in enumerate((1, 4, 2, 5, 3, 6))
    for a in (["relational", "ontology"] if i % 2 == 0 else ["ontology", "relational"])
]
WORK = RUN / "work"
CONS = ["credit", "batch", "audit"]


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def write(p, obj):
    with p.open("x") as f:
        f.write(dump(obj))


def load(p):
    return json.loads(p.read_text())


def stamp():
    return datetime.now(timezone.utc).isoformat()


def hashes(where):
    return {
        str(f.relative_to(where)): sha(f)
        for f in sorted(where.rglob("*"))
        if f.is_file() and "__pycache__" not in f.parts
    }


def basecase():
    sys.path.insert(0, str(START))
    from service import baseline

    d = baseline()
    from oracle import ledger

    example = dict(
        code="base", data=d, expected=[ledger(d, d["root"], "standard", CLOSE)[0]]
    )
    example["gold"] = golden(example)
    return example


def pack(private):
    label = ("private" if private else "public") + "-key.json"
    return load(RUN / "sealed" / label)


def workspace(place, arm):
    place.mkdir(parents=True, exist_ok=False)
    for name in ["service.py", "finance.ttl", "snapshot.json"]:
        shutil.copy(START / name, place / name)
    shutil.copy(START / (arm + ".py"), place / "backend.py")


def worker(place, path, arm, samples, consumers, regress=True):
    path.mkdir(parents=True, exist_ok=False)
    payload = dict(
        out=str(path),
        arm=arm,
        items={c["code"]: c["data"] for c in samples},
        consumers=consumers,
        regress=regress,
    )
    started = time.monotonic()
    p = subprocess.run(
        [sys.executable, "-B", str(KIT / "evaluator/worker.py")],
        cwd=place,
        text=True,
        input=dump(payload),
        capture_output=True,
        timeout=90,
    )
    write(
        path / "log.json",
        dict(
            utc=stamp(),
            seconds=time.monotonic() - started,
            exit=p.returncode,
            stderr=p.stderr,
            code=hashes(place),
        ),
    )
    if p.returncode:
        raise RuntimeError(p.stderr)
    outputs = json.loads(p.stdout)
    write(path / "outputs.json", outputs)
    grades = {
        c["code"]: {n: score(c, n, outputs[c["code"]][n]) for n in consumers}
        for c in samples
    }
    if regress:
        grades["regression"] = {
            c.key: outputs["regression"][c.key] == c.expected for c in cases()
        }
    write(path / "grades.json", grades)
    return grades


def ok(g):
    return all(all(v.values()) for v in g.values())


def qualify():
    assert digest(load(START / "snapshot.json")) == FROZEN
    out = RUN / "qualification"
    data = basecase()
    for arm in ["relational", "ontology"]:
        place = out / arm / "base"
        workspace(place, arm)
        grade = worker(place, out / arm / "results", arm, [data], CONS)
        if not ok(grade):
            raise RuntimeError(grade)
        print(
            arm, "baseline parity", len(grade["regression"]), "original + 3 consumers"
        )
    record = load(out / "ontology/results/outputs.json")["base"]
    mutations = []

    def reject(name, consumer, patch):
        broken = copy.deepcopy(record[consumer])
        patch(broken)
        assert not score(data, consumer, broken)
        mutations.append(name)

    reject("omission", "credit", lambda r: r["value"][0]["members"].pop())
    reject("amount", "credit", lambda r: r["value"][0].update(usage=12))
    reject("duplicate", "batch", lambda r: r["persisted"].append(r["persisted"][0]))
    reject("proof", "audit", lambda r: r["value"][0]["claims"].update(bogus="control"))
    reject("policy", "audit", lambda r: r["value"][0].update(policy="old"))
    reject("source", "audit", lambda r: r["value"][0]["refs"].pop())
    denial = next(c for c in pack(False) if c["code"].endswith("-D"))
    for label, probe in [
        (
            "read",
            dict(
                value={"denied": True},
                events=[["deny"], ["read", [], []]],
                persisted=[],
            ),
        ),
        ("persist", dict(value={"denied": True}, events=[["deny"]], persisted=[{}])),
    ]:
        assert not score(denial, "batch", probe)
        mutations.append(label)
    write(out / "negative.json", mutations)
    print("Negative controls rejected", len(mutations))


def freeze():
    assert (RUN / "qualification/negative.json").exists()
    mapping = {}
    for t, arm in ORDER:
        place = WORK / (t + "-" + arm)
        workspace(place, arm)
        mapping[place.name] = hashes(place)
    write(
        RUN / "design.json",
        dict(
            order=ORDER,
            original=mapping,
            kit=hashes(KIT),
            fixtures=hashes(RUN / "sealed"),
            frozen=stamp(),
            python=platform.python_version(),
            packages={k: version(k) for k in ["rdflib", "openai"]},
            model="gpt-6-luna",
            effort="low",
            seed=1730,
            budget_nano=550000000,
        ),
    )


def checkpoint(t, arm, stage):
    info = load(RUN / "design.json")
    assert hashes(KIT) == info["kit"] and hashes(RUN / "sealed") == info["fixtures"]
    place = WORK / (t + "-" + arm)
    original = info["original"][place.name]
    before = hashes(place)
    assert all(before.get(k) == v for k, v in original.items() if k != "backend.py")
    out = RUN / "checkpoints" / place.name
    first = out / "A"
    if stage == "A":
        assert not first.exists()
        index = ORDER.index((t, arm))
        if index:
            assert (
                RUN / "checkpoints" / "-".join(ORDER[index - 1]) / "A" / "passed.json"
            ).exists()
        trial = out / ("development-" + str(len(list(out.glob("development-*"))) + 1))
        grades = worker(
            place,
            trial,
            arm,
            [x for x in pack(False) if x["code"].startswith(t + "-")],
            ["credit"],
            False,
        )
        if not ok(grades):
            raise RuntimeError(grades)
        shutil.copytree(place, first / "src")
        diff = "".join(
            difflib.unified_diff(
                (START / (arm + ".py")).read_text().splitlines(True),
                (place / "backend.py").read_text().splitlines(True),
                fromfile=arm,
                tofile=t,
            )
        )
        (first / "delta.patch").write_text(diff)
        write(first / "passed.json", dict(at=stamp(), hashes=before, trial=trial.name))
        print(
            place.name,
            "A",
            len(grades),
            "pass. Added/removed lines",
            sum(
                l.startswith("+") and not l.startswith("+++") for l in diff.splitlines()
            ),
            sum(
                l.startswith("-") and not l.startswith("---") for l in diff.splitlines()
            ),
        )
    else:
        assert stage in ("B", "C")
        if stage == "B":
            assert before == load(first / "passed.json")["hashes"]
        elif stage == "C":
            assert (out / "B/grades.json").exists()
            public = worker(
                place,
                out / "integration-check",
                arm,
                [x for x in pack(False) if x["code"].startswith(t + "-")],
                CONS,
            )
            if not ok(public):
                raise RuntimeError(public)
        sample = [x for x in pack(True) if x["code"].startswith(t + "-")]
        g = worker(place, out / stage, arm, sample, CONS)
        shutil.copytree(place, out / stage / "src")
        if stage == "C":
            rollback = out / "restored"
            workspace(rollback, arm)
            assert hashes(rollback) == original
            back = worker(rollback, out / "rollback", arm, [basecase()], CONS)
            assert ok(back)
        return g


if __name__ == "__main__":
    action = sys.argv[1]
    if action == "qualify":
        qualify()
    elif action == "freeze":
        freeze()
    elif action == "A":
        checkpoint(sys.argv[2], sys.argv[3], action)
    elif action in ("B", "C"):
        allgrades = {"-".join(pair): checkpoint(*pair, action) for pair in ORDER}
        write(RUN / (action + ".json"), allgrades)
        print(action, "sealed", len(allgrades), "forks")
        if action == "C":
            print("all final checks", all(ok(g) for g in allgrades.values()))
