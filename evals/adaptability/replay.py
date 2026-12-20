"""Rebuild the 12 recorded changes, including all checkpoints, in a new offline workspace."""

import os, sys, subprocess, tempfile, shutil
from pathlib import Path

HERE = Path(__file__).resolve().parent


def launch(args, env):
    subprocess.run([sys.executable, "-B", *map(str, args)], env=env, check=True)


def replay(target, source):
    target.mkdir(parents=True, exist_ok=False)
    env = {
        **os.environ,
        "STUDY_RUN": str(target),
        "PYTHONPATH": str(Path.cwd()),
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    kit = HERE / "kit"
    if source:
        shutil.copytree(source / "sealed", target / "sealed")
    else:
        for name in ("seal", "oracle"):
            launch([kit / "evaluator" / (name + ".py"), target / "sealed"], env)

    def offline(*argv):
        launch([kit / "evaluator/run.py", *argv], env)

    offline("qualify")
    offline("freeze")
    import json

    for ticket, arm in json.loads((target / "design.json").read_text())["order"]:
        name = ticket + "-" + arm
        patch = HERE / "changes" / (name + ".patch")
        if patch.stat().st_size:
            subprocess.run(
                ["patch", "-s", "-F", "0", "backend.py"],
                cwd=target / "work" / name,
                input=patch.read_bytes(),
                check=True,
            )
        offline("A", ticket, arm)
    for stage in ("B", "C"):
        offline(stage)
    launch([kit / "preflight.py", "releases"], env)
    if source:
        for f in ("B.json", "C.json"):
            if (source / f).read_bytes() != (target / f).read_bytes():
                raise RuntimeError("Different grades")
        for f in (source / "checkpoints").glob("*/[BC]/outputs.json"):
            if f.read_bytes() != (target / f.relative_to(source)).read_bytes():
                raise RuntimeError("Different outputs")
        print("Offline outputs and grades reproduced exactly.")


if __name__ == "__main__":
    import argparse

    p = argparse.ArgumentParser()
    p.add_argument(
        "--original",
        type=Path,
        help="Use the saved inputs and require byte-identical offline results.",
    )
    p.add_argument("target", type=Path, help="New directory, must not exist.")
    a = p.parse_args()
    replay(a.target.resolve(), a.original.resolve() if a.original else None)
