"""Check isolated, read-only bindings for unscored half validation."""

import json
import os
import sys
from pathlib import Path

from esi.harbor.source import sha
from hc16.contract import canonical, digest, require
from scripts.h16_half_data import HOME, LIST, inventory
from scripts.h16_half_questions import questions


def pins():
    fixed = [
        Path(f)
        for f in [
            "demo/analyst.py",
            "demo/analyst.html",
            "demo/agent.py",
            "scripts/h16_deploy.py",
            "scripts/h16_cases.py",
            "docs/harbor-v16-half-run.md",
            "docs/harbor-v16-cases.json",
            "output/v16/private/half-oracle.json",
        ]
    ]
    fixed.extend(
        [
            LIST,
            HOME / "index.json",
            HOME / "questions.json",
            HOME / "bundles/half/manifest.json",
        ]
    )
    fixed.extend(Path("hc16").glob("*.py"))
    fixed.extend(
        Path("scripts") / n
        for n in (
            "h16_half_pin.py",
            "h16_half_data.py",
            "h16_half_host.py",
            "h16_half_questions.py",
            "h16_half_ui.cjs",
        )
    )
    records, releases = inventory()
    oracle = json.loads(fixed[7].read_text())
    tasks = questions()
    require(
        set(oracle) == set(records)
        and all(
            oracle[k]["source_sha256"] == v["variant_digest"]
            and oracle[k]["question_spec_sha256"] == digest(tasks[k])
            for k, v in records.items()
        ),
        "oracle mismatch",
    )
    require(
        questions() == json.loads((HOME / "questions.json").read_text()),
        "question mismatch",
    )
    require(
        records == json.loads((HOME / "index.json").read_text()), "evidence mismatch"
    )
    meta = json.loads((HOME / "bundles/half/manifest.json").read_text())
    require(set(meta["releases"]) == set(releases), "release mismatch")
    require(sha(HOME / "bundles/half/graph.nq.gz") == meta["graph"], "graph mismatch")
    return {str(p): sha(p) for p in fixed}


if __name__ == "__main__":
    os.umask(0o077)
    freeze = HOME / "freeze.json"
    data = pins()
    if "--freeze" in sys.argv:
        with freeze.open("x") as f:
            f.write(canonical(data))
    require(json.loads(freeze.read_text()) == data, "bindings changed")
    print("Checked", len(data), "bindings", sha(freeze))
