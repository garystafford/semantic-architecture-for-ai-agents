"""Deploy the two local Harbor services only. No bank mutations or model calls."""

import fcntl
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import httpx

from esi.harbor.release import activate, prepare


def compose(*args, capture=False):
    return subprocess.run(
        ["docker", "compose", "-f", "compose.harbor.yaml", *args],
        text=True,
        check=True,
        stdout=subprocess.PIPE if capture else None,
    ).stdout


def wait_ready():
    with httpx.Client(trust_env=False, timeout=10) as client:
        for _ in range(90):
            try:
                if client.get("http://127.0.0.1:8094/ready").status_code == 200:
                    return
            except httpx.HTTPError:
                pass
            time.sleep(2)
    raise RuntimeError("Harbor readiness failed")


# The disposable probe has no published ports. It loads the candidate, including
# the exact packaged code, against the TDB2 service before the active pointer moves.
PROBE = """
import time
import httpx
from esi.harbor.api import create_app
from esi.harbor.operations import Runtime
rt = Runtime(candidate=True)
app = create_app(rt)
for _ in range(90):
    rt.current()
    try:
        rt.graph.ready()
        break
    except httpx.TransportError:
        time.sleep(2)
else:
    raise RuntimeError('Fuseki not ready')
print('Validated candidate', rt.key)
"""


def deploy(home, graph):
    state = home / "state"
    pointer = state / "current"
    old = pointer.read_bytes() if pointer.exists() else None
    compose("config", "--quiet")
    if old:
        ident = json.loads(old)["id"]
        prior = json.loads((state / (ident + ".json")).read_text())
        if prior["graph"] != graph:
            raise RuntimeError(
                "Stage a changed graph in a separate project and release directory"
            )
        container = compose("ps", "-q", "semantic", capture=True).strip()
        if not container:
            raise RuntimeError("Restore the prior API before replacing it")
        image, tag = subprocess.check_output(
            [
                "docker",
                "inspect",
                "--format",
                "{{.Image}} {{.Config.Image}}",
                container,
            ],
            text=True,
        ).split()
    compose("build")
    if not (home / graph / "validated").exists():
        subprocess.run(["sh", "harbor/publish"], check=True)
    key = prepare(home, graph)
    compose("up", "-d", "--no-build", "--no-recreate", "ontology")
    compose("run", "--rm", "-T", "--no-deps", "semantic", "python", "-c", PROBE)
    if old != (pointer.read_bytes() if pointer.exists() else None):
        raise RuntimeError("Another deployment has changed the release")
    activate(state, key)
    up = ("up", "-d", "--no-build", "--force-recreate", "--no-deps", "semantic")
    try:
        compose(*up)
        wait_ready()
        subprocess.run(
            [
                sys.executable,
                "-m",
                "pytest",
                "-q",
                "tests/test_harbor.py::test_live_harbor",
            ],
            env={**os.environ, "HARBOR_LIVE": "1"},
            check=True,
        )
    except BaseException:
        failed = state / ("failed-" + json.loads(pointer.read_text())["epoch"])
        pointer.replace(failed)
        if old and not (state / (ident + ".revoked")).exists():
            restore = state / "restore"
            restore.write_bytes(old)
            restore.replace(pointer)
            subprocess.run(["docker", "image", "tag", image, tag], check=True)
            compose(*up)
            wait_ready()
        else:
            compose("stop", "semantic")
        raise
    print("Active Harbor release", key)


if __name__ == "__main__":
    home = Path(os.environ["HARBOR_HOME"])
    with (home / "deploy.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        deploy(home, os.environ["GRAPH_ID"])
