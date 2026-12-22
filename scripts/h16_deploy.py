"""Bind the immutable publication, service images, private grants and persistent Docker volumes."""

import hashlib
import io
import json
import os
import subprocess
import sys
import tarfile
from pathlib import Path

from esi.harbor.source import sha
from hc16.contract import canonical, digest, require
from hc16.native import root
from scripts.h16_load import private


def run(*args, **kw):
    return subprocess.run(["docker", *args], check=True, **kw)


def pack(files):
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w", format=tarfile.USTAR_FORMAT) as tar:
        for path, name in files:
            require(path.is_file() and not path.is_symlink(), "input path")
            tar.add(path, arcname=name)
    return out.getvalue()


def deploy(name, only=False, validation=False):
    os.umask(0o077)
    require(name not in ("r1",), "quarantined release")
    bundle = root() / "bundles" / name
    manifest = bundle / "manifest.json"
    mid = sha(manifest)
    meta = json.loads(manifest.read_text())
    require(sha(bundle / "graph.nq.gz") == meta["graph"], "graph input")
    build = [(Path("deployment16") / x, x) for x in ["Dockerfile", "Temporal.java"]] + [
        (f, str(f))
        for f in sorted(Path("hc16").glob("*"))
        if f.suffix in (".py", ".ttl", ".html", ".js", ".css")
    ]
    tag = digest([(name, sha(f)) for f, name in build])
    env = dict(
        os.environ,
        BUILD_ID=tag,
        GRAPH_BUILD=digest([(n, sha(p)) for p, n in build[:2]]),
        MANIFEST_ID=mid,
        GRAPH_VERSION=meta["graph"],
    )
    if validation and name == "half" and root() == Path("output/v16/half1"):
        selected = json.loads((root() / "index.json").read_text())
        required = {r["release"] for r in selected.values() if r["release"]}
        require(
            len(selected) == 116
            and set(meta["releases"]) == required
            and all(
                n.startswith("h16h") and v["domain"] in ("cases", "retail")
                for n, v in meta["releases"].items()
            ),
            "dedicated validation populations only",
        )
        env.update(HC16_PORT="8097", COMPOSE_PROJECT_NAME="harbor-half-v16")
    elif validation:
        require(
            all(v["domain"] == "cases" for v in meta["releases"].values()),
            "test population only",
        )
        env.update(HC16_PORT="8097", COMPOSE_PROJECT_NAME="harbor-validation-v16")
    else:
        env.update(HC16_PORT="8096", COMPOSE_PROJECT_NAME="harbor-v16")
    (root() / (name + ".env")).write_text(
        "".join(
            k + "=" + env[k] + "\n"
            for k in (
                "BUILD_ID",
                "GRAPH_BUILD",
                "MANIFEST_ID",
                "GRAPH_VERSION",
                "COMPOSE_PROJECT_NAME",
                "HC16_PORT",
            )
        )
    )
    images = {}
    for component in ["ontology"] if only else ["ontology", "semantic"]:
        image = f"harbor-{component}-v16:" + (
            env["GRAPH_BUILD"] if component == "ontology" else tag
        )
        run(
            "build",
            "--network=none",
            "--target",
            component,
            "-t",
            image,
            "-",
            input=pack(build),
        )
        images[component] = image

    def stage(suffix, files):
        volume = "hc16-" + mid + "-" + suffix
        if (
            subprocess.run(
                ["docker", "volume", "inspect", volume],
                capture_output=True,
                check=False,
            ).returncode
            == 0
        ):
            return
        run("volume", "create", volume)
        run(
            "run",
            "--rm",
            "-i",
            "--network",
            "none",
            "--entrypoint",
            "tar",
            "-v",
            volume + ":/vol",
            images["ontology"],
            "-xf",
            "-",
            "-C",
            "/vol",
            input=pack(files),
        )

    keys = root() / "secrets"
    g = (keys / "graph", "graph")
    stage("graphkey", [g])
    stage("nq", [(bundle / "graph.nq.gz", "graph.nq.gz")])
    if not only:
        readers = [g]
        for release in meta["releases"]:
            for source in ["kyc", "core", "risk", "lending", "trading"]:
                user = release + "_" + source
                readers.append((keys / user, user))
        grants = {}
        for role in [
            "analyst",
            "aggregate",
            "aggregate2",
            "relationship",
            "retail",
            "combined",
            "scenario",
            "denied",
        ]:
            token = private(keys / ("user-" + role))
            grants[hashlib.sha256(token.encode()).hexdigest()] = role
        (keys / "grants.json").write_text(canonical(grants))
        stage("readers", readers + [(keys / "grants.json", "grants.json")])
        stage(
            "release",
            [(p, p.name) for p in bundle.iterdir() if p.suffix in (".json", ".sqlite")],
        )
    run(
        "compose",
        "-f",
        "compose.v16.yaml",
        "up",
        "-d",
        "--no-build",
        *images.keys(),
        env=env,
    )


if __name__ == "__main__":
    deploy(sys.argv[1], "--graph" in sys.argv, "--validation" in sys.argv)
