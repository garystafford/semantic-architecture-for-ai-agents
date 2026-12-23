"""Bind the immutable publication, service images, private grants and persistent Docker volumes."""

import argparse
import hashlib
import io
import json
import os
import re
import subprocess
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
            info = tar.gettarinfo(str(path), arcname=name)
            # The viewer runs as node (1000). Never inherit a publisher's host UID.
            info.uid = info.gid = 1000 if name == "graph" else 0
            info.uname = info.gname = ""
            info.mode = 0o400
            with path.open("rb") as reader:
                tar.addfile(info, reader)
    return out.getvalue()


def deploy(name, only=False, validation=False, prepare_only=False):
    os.umask(0o077)
    require(re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]*", name), "bundle name")
    require(name != "r1", "quarantined release")
    bundle = root() / "bundles" / name
    manifest = bundle / "manifest.json"
    mid = sha(manifest)
    meta = json.loads(manifest.read_text())
    require(sha(bundle / "graph.nq.gz") == meta["graph"], "graph input")
    require(meta["bundle"] == name, "bundle mismatch")
    graph = [Path("deployment/Dockerfile"), Path("deployment/Temporal.java")]
    app = [Path(".dockerignore"), Path("pyproject.toml"), graph[0]]
    for folder in ("esi", "hc16"):
        app.extend(
            sorted(
                p
                for p in Path(folder).rglob("*")
                if p.suffix in (".py", ".json", ".ttl")
            )
        )

    env = dict(
        os.environ,
        BUILD_ID=digest([(str(p), sha(p)) for p in app]),
        GRAPH_BUILD=digest([(str(p), sha(p)) for p in graph]),
        MANIFEST_ID=mid,
        GRAPH_VERSION=meta["graph"],
        APP_BUNDLE=name,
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
        env.update(HC16_PORT="8097", COMPOSE_PROJECT_NAME="harbor-half")
    elif validation:
        require(
            all(v["domain"] == "cases" for v in meta["releases"].values()),
            "test population only",
        )
        env.update(HC16_PORT="8097", COMPOSE_PROJECT_NAME="harbor-validation")
    else:
        env.update(HC16_PORT="8096", COMPOSE_PROJECT_NAME="harbor")
    project = env["COMPOSE_PROJECT_NAME"]
    compose = ("compose", "-p", project, "-f", "compose.app.yaml")
    services = ["ontology"]
    if not only:
        services.append("semantic")
        if not validation:
            services.append("explorer")
    run(*compose, "build", *services, env=env)

    def stage(suffix, files):
        volume = f"{project}_{mid}_{suffix}"
        image = "harbor-ontology:" + env["GRAPH_BUILD"]
        probe = subprocess.run(
            ["docker", "volume", "inspect", volume], capture_output=True, check=False
        )
        if probe.returncode:
            archive = pack(files)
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
                image,
                "-xf",
                "-",
                "-C",
                "/vol",
                input=archive,
            )
        # Refuse incomplete stages or credentials from another installation.
        checks = "".join(f"{sha(path)}  /vol/{entry}\n" for path, entry in files)
        run(
            "run",
            "--rm",
            "-i",
            "--network",
            "none",
            "--read-only",
            "--entrypoint",
            "sha256sum",
            "-v",
            volume + ":/vol:ro",
            image,
            "--check",
            "--status",
            "-",
            input=checks.encode(),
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
    fields = (
        "APP_BUNDLE",
        "BUILD_ID",
        "GRAPH_BUILD",
        "MANIFEST_ID",
        "GRAPH_VERSION",
        "COMPOSE_PROJECT_NAME",
        "HC16_PORT",
    )
    destination = root() / ("app.env" if not validation else name + ".env")
    if only:
        destination = root() / (name + ".graph.env")
    if not prepare_only:
        run(
            *compose,
            "up",
            "-d",
            "--no-build",
            "--pull",
            "never",
            "--wait",
            *services,
            env=env,
        )
    pending = destination.with_suffix(".env.tmp")
    pending.write_text("".join(f"{k}={env[k]}\n" for k in fields))
    pending.replace(destination)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle")
    parser.add_argument("--graph", action="store_true")
    parser.add_argument("--validation", action="store_true")
    parser.add_argument("--prepare-only", action="store_true")
    args = parser.parse_args()
    deploy(args.bundle, args.graph, args.validation, args.prepare_only)
