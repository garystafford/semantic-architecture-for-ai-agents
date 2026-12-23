"""Bind the immutable publication, service images, private grants and persistent Docker volumes."""

import argparse
import hashlib
import json
import os
import re
import subprocess
from pathlib import Path

from esi.harbor.source import sha
from hc16.contract import canonical, digest, require
from hc16.native import root
from scripts.h16_load import private
from scripts.verify_runtime import check_bundle


def run(*args, **kw):
    return subprocess.run(["docker", *args], check=True, **kw)


def read_secret(path):
    require(path.is_file() and not path.is_symlink(), "Missing or linked secret")
    value = private(path)
    require(value, "Empty secret")
    return value


def write_secret(path, values):
    # Never overwrite a live secret or silently mix two installations.
    content = canonical(values)
    if path.exists() or path.is_symlink():
        require(read_secret(path) == content, "Existing secret mismatch")
    else:
        with path.open("x") as f:
            f.write(content)


def prepare_secrets(keys, releases, mid):
    readers = {}
    for release in releases:
        for source in ("kyc", "core", "risk", "lending", "trading"):
            user = release + "_" + source
            readers[user] = read_secret(keys / user)
    grants = {}
    for role in (
        "analyst",
        "aggregate",
        "aggregate2",
        "relationship",
        "retail",
        "combined",
        "scenario",
        "denied",
    ):
        path = keys / ("user-" + role)
        require(not path.is_symlink(), "Linked role token")
        token = private(path)
        grants[hashlib.sha256(token.encode()).hexdigest()] = role
    write_secret(keys / "grants.json", grants)
    write_secret(keys / f"readers-{mid}.json", readers)


def deploy(name, only=False, validation=False, prepare_only=False, no_build=False):
    os.umask(0o077)
    require(re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]*", name), "bundle name")
    require(name != "r1", "quarantined release")
    bundle = root() / "bundles" / name
    meta = check_bundle(bundle)
    mid = sha(bundle / "manifest.json")
    keys = root() / "secrets"
    read_secret(keys / "graph")
    viewer_uid = (keys / "graph").stat().st_uid
    require(only or validation or viewer_uid > 0, "Use a non-root graph key owner")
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
        HC16_HOME=str(root().resolve()),
        EXPLORER_UID=str(viewer_uid),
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
    elif name.startswith("credit2_"):
        # Separate state, graphs and ports. Preserve the installed stack.
        env.update(
            HC16_PORT="8098",
            EXPLORER_PORT="10445",
            COMPOSE_PROJECT_NAME="harbor-credit2",
            PLATFORM_VOLUME_PROJECT="harbor-credit2",
            PLATFORM_VOLUMES_EXTERNAL="false",
        )
    else:
        env.update(HC16_PORT="8096", COMPOSE_PROJECT_NAME="knowledge-platform")
    project = env["COMPOSE_PROJECT_NAME"]
    if validation:
        # A local migration may point the primary stack at external volumes.
        env.update(PLATFORM_VOLUME_PROJECT=project, PLATFORM_VOLUMES_EXTERNAL="false")
    compose = ("compose", "-p", project, "-f", "compose.knowledge-platform.yaml")
    services = ["ontology"]
    if not only:
        services.append("semantic")
        if not validation:
            services.append("explorer")
        prepare_secrets(keys, meta["releases"], mid)
    run(*compose, "config", "--quiet", env=env)
    if not no_build:
        run(*compose, "build", *services, env=env)

    fields = (
        "APP_BUNDLE",
        "EXPLORER_UID",
        "BUILD_ID",
        "GRAPH_BUILD",
        "MANIFEST_ID",
        "GRAPH_VERSION",
        "COMPOSE_PROJECT_NAME",
        "HC16_PORT",
    )
    destination = root() / ("app.env" if not validation else name + ".env")
    if project == "harbor-credit2":
        destination = root() / "credit2.env"
        fields += (
            "EXPLORER_PORT",
            "PLATFORM_VOLUME_PROJECT",
            "PLATFORM_VOLUMES_EXTERNAL",
        )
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
    parser.add_argument(
        "--no-build", action="store_true", help="Use existing local images"
    )
    args = parser.parse_args()
    deploy(args.bundle, args.graph, args.validation, args.prepare_only, args.no_build)
