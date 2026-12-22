"""Build and validate the isolated Harbor release using only durable named volumes."""

import fcntl
import json
import os
import secrets
import shutil
import subprocess
import sys
import tarfile
from datetime import datetime, timezone
from pathlib import Path

from esi.harbor.book_classification import reviews
from esi.harbor.book_finance import value_book
from esi.harbor.book_graph import projection, serialize
from esi.harbor.book_source import READER, TABLES, ensure, links_from_index
from esi.harbor.portfolio import POLICY, definition
from esi.harbor.release import release
from esi.harbor.source import BASE, canonical, digest, sha, verify_bank
from scripts.harbor_deploy import wait_ready
from scripts.portfolio_sources import install
from scripts.provision_native import HOME as CONFIG

HOME = Path("output/milestone-b")
BASELINE = Path("output/harbor")
ORIGINAL = Path(
    "../../../projects/enterprise-semantic-intelligence/output/enterprise/bank"
).resolve()
PROJECT = "harbor-v14-local"
BASE_ID = "141a13b973275b915ef2e2f98bc57c9a665b47197bfdf2a1ec1c1d5e64398434"
COMPOSE = Path("compose.portfolio.yaml")


def docker(*args, env=None, capture=False):
    return subprocess.run(
        ["docker", *map(str, args)],
        check=True,
        env=env,
        text=True,
        stdout=subprocess.PIPE if capture else None,
    ).stdout


def inspect(service, field):
    raw = docker(
        "inspect",
        "--format",
        "{{json ." + field + "}}",
        PROJECT + "-" + service + "-1",
        capture=True,
    )
    return json.loads(raw)


def compose(config, env, *args):
    return docker(
        "compose", "-p", PROJECT, "-f", config, *args, env={**os.environ, **env}
    )


def populate(volume, image, files):
    # Stream a fixed allowlist over stdin. No Docker Desktop host shares or build secrets.
    cmd = [
        "docker",
        "run",
        "--rm",
        "-i",
        "--network",
        "none",
        "--read-only",
        "--entrypoint",
        "tar",
        "-v",
        volume + ":/out",
        image,
        "-C",
        "/out",
        "-xf",
        "-",
    ]
    with subprocess.Popen(cmd, stdin=subprocess.PIPE) as child:
        with tarfile.open(mode="w|", fileobj=child.stdin, dereference=True) as archive:
            for name, p in files.items():
                ensure(p.is_file() and not p.is_symlink(), "Unsafe deployment input")
                info = archive.gettarinfo(str(p), arcname=name)
                info.uid = info.gid = 0
                info.mode = 0o600
                info.uname = info.gname = ""
                with p.open("rb") as f:
                    archive.addfile(info, f)
        child.stdin.close()
        ensure(child.wait() == 0, "Volume import failed")


def stage(work):
    verify_bank(ORIGINAL)
    original = BASELINE / "verified" / BASE_ID
    graph = (original / "validated").read_text().strip()
    prior = json.loads((original / "state" / (BASE_ID + ".json")).read_text())
    ensure(digest(prior) == BASE_ID and prior["graph"] == graph, "Bad Meridian receipt")
    bundle = release(BASELINE, graph)
    ensure(bundle["extract"] == prior["extract"], "Meridian input changed")
    native = install(HOME)
    folder = HOME / "book"
    index = sha(folder / "resolution.sqlite")
    links = links_from_index(folder, native)
    catalog = projection(native, links, index)
    value_book(native, links, {})
    reviews(native, links, POLICY, {})
    path = work / "book.nq"
    serialize(catalog, path)
    path.write_bytes(b"".join(sorted(path.read_bytes().splitlines(keepends=True))))
    book_id = sha(path)
    bundle["portfolio"] = {
        "graph": book_id,
        "index": index,
        "manifest": sha(folder / "manifest.json"),
        "definition": definition(),
    }
    bundle["issued_at"] = datetime.now(timezone.utc).isoformat()
    key = digest(bundle)
    pointer = {
        "id": key,
        "epoch": secrets.token_hex(16),
        "at": datetime.now(timezone.utc).isoformat(),
    }
    (work / "current").write_text(canonical(pointer))
    (work / (key + ".json")).write_text(canonical(bundle))
    for name in ("service", "graph"):
        ensure((BASELINE / name).stat().st_mode & 0o077 == 0, "Unsafe original secret")
        if not (HOME / name).exists():
            shutil.copyfile(BASELINE / name, HOME / name)
        ensure(sha(BASELINE / name) == sha(HOME / name), "Credential mismatch")
    if not (HOME / "tokens.json").exists():
        tokens = json.loads((BASELINE / "tokens.json").read_text())
        tokens["portfolio"] = secrets.token_urlsafe(32)
        (HOME / "tokens.json").write_text(canonical(tokens))
    group_volume = next(
        r["Name"]
        for r in inspect("ontology", "Mounts")
        if r["Destination"] == "/tdb" and r["Type"] == "volume"
    )
    ensure(group_volume == PROJECT + "_harbor-tdb", "Unexpected group volume")
    env = {
        "GRAPH_ID": graph,
        "BOOK_ID": book_id,
        "BUNDLE": key,
        "GROUP_VOLUME": group_volume,
    }
    (work / "compose.env").write_text(
        "".join(k + "=" + v + "\n" for k, v in env.items())
    )
    shutil.copyfile(COMPOSE, work / COMPOSE.name)
    return env, native


def build(work, env, native):
    key = env["BUNDLE"]
    image = "harbor-book-semantic:" + key
    compose(COMPOSE, env, "config", "--quiet")
    compose(COMPOSE, env, "build")
    vols = {
        n: "hc-" + key + "-" + n
        for n in ("key", "readers", "inputs", "book", "audit", "stage")
    }
    existing = set(docker("volume", "ls", "-q", capture=True).splitlines())
    ensure(
        not (existing & set(vols.values())),
        "Use existing sealed volumes for this release",
    )
    for vol in vols.values():
        docker("volume", "create", vol)
    inputs = {
        "state/current": work / "current",
        "state/" + key + ".json": work / (key + ".json"),
        "inventory.sqlite": BASELINE / "extract/inventory.sqlite",
        "tokens.json": HOME / "tokens.json",
        **{"bank/" + name: ORIGINAL / name for name in BASE["bank"]},
        **{
            "book/" + name: HOME / "book" / name
            for name in ("resolution.sqlite", "manifest.json")
        },
    }
    readers = {
        prefix + s: CONFIG / (prefix + s + ".secret")
        for prefix in ("study4_", READER)
        for s in set(TABLES.values())
    }
    ensure(
        all(p.stat().st_mode & 0o077 == 0 for p in readers.values()),
        "Reader credentials not private",
    )
    populate(vols["key"], image, {"graph": HOME / "graph"})
    populate(
        vols["readers"],
        image,
        {**readers, "graph": HOME / "graph", "service": HOME / "service"},
    )
    populate(vols["stage"], image, {"book.nq": work / "book.nq"})
    populate(vols["inputs"], image, inputs)
    diagnostic = native["parties"]
    root = next(r["_id"] for r in diagnostic if r["legal_name"] == "Calder Works")
    output = docker(
        "run",
        "--rm",
        "--network",
        "none",
        "--read-only",
        "--tmpfs",
        "/tmp",
        "-v",
        vols["book"] + ":/books",
        "-v",
        vols["stage"] + ":/stage:ro",
        "-e",
        "DIAGNOSTIC_ROOT=" + root,
        "-e",
        "GRAPH_ID=" + env["GRAPH_ID"],
        "-e",
        "BOOK_ID=" + env["BOOK_ID"],
        "--entrypoint",
        "java",
        "harbor-book-ontology:" + key,
        "-cp",
        "/app/fuseki.jar:/app",
        "Portfolio",
        "publish",
        capture=True,
    )
    (work / "publication.log").write_text(output)
    print(output, flush=True)
    # Authentication and both pinned indexes must load before any service is changed.
    compose(
        COMPOSE,
        env,
        "run",
        "--rm",
        "-T",
        "--no-deps",
        "semantic",
        "python",
        "-c",
        "from esi.harbor.operations import Runtime; r=Runtime(); r.current(); r.portfolio.verify(); print(r.key)",
    )


def prior_config():
    current = HOME / "active"
    if current.exists():
        old = HOME / current.read_text().strip()
        return old / COMPOSE.name, dict(
            line.split("=", 1)
            for line in (old / "compose.env").read_text().splitlines()
        )
    # Only for restoring the original pre-migration deployment if cutover fails.
    env = {}
    for line in (BASELINE / "local.env").read_text().splitlines():
        name, _, val = line.removeprefix("export ").partition("=")
        if name in {"HARBOR_HOME", "BANK_DIR", "GRAPH_ID", "HARBOR_READERS"}:
            env[name] = val
    return Path("compose.harbor.yaml"), env


def audit(work, key):
    folder = work / "audit"
    folder.mkdir()
    docker("cp", PROJECT + "-semantic-1:/audit/.", folder)
    records = [json.loads(p.read_text()) for p in folder.glob("*.json")]
    accepted = [
        r
        for r in records
        if r["operation"] == "analyze_portfolio" and r["outcome"] == "permitted"
    ]
    ensure(
        {r["transport"] for r in accepted} == {"MCP", "REST"}, "Missing transport trace"
    )
    for r in accepted:
        ensure(r["release"] == key and r["caller"] == "portfolio", "Mixed release")
        ensure(
            {n["system"] for n in r["native"]} == set(TABLES.values()),
            "Missing native operation",
        )
        ensure(
            {q["dataset"] for q in r["sparql"]} == {"book", "membership"},
            "Missing ontology operation",
        )
        ensure(
            all(n["party"] and n["root"] for n in r["contributions"]),
            "Missing attribution",
        )
    for r in records:
        if r["operation"] == "analyze_portfolio" and r["outcome"] == "denied":
            ensure(
                not r.get("native") and not r.get("sparql"), "Denied caller read data"
            )
    print("Verified audit events", len(records), "portfolio decisions", len(accepted))


def deploy():
    work = HOME / datetime.now(timezone.utc).strftime("release-%Y%m%dT%H%M%S%f")
    work.mkdir()
    for name in ("semantic", "ontology"):
        ensure(inspect(name, "State")["Running"], "Prior service unavailable")
    print(work, flush=True)
    old, previous = prior_config()
    env, native = stage(work)
    build(work, env, native)
    key = env["BUNDLE"]
    changed = False
    try:
        changed = True
        compose(
            COMPOSE,
            env,
            "up",
            "-d",
            "--no-build",
            "--force-recreate",
            "ontology",
            "semantic",
        )
        wait_ready()
        for service in ("ontology", "semantic"):
            mounts = inspect(service, "Mounts")
            ensure(
                all(m["Type"] in {"volume", "tmpfs"} for m in mounts),
                "Host bind mount remains",
            )
            (work / (service + "-mounts.json")).write_text(canonical(mounts))
        # Recreate both services using only the sealed images and named volumes.
        compose(
            COMPOSE,
            env,
            "up",
            "-d",
            "--no-build",
            "--force-recreate",
            "ontology",
            "semantic",
        )
        wait_ready()
        subprocess.run(
            [
                sys.executable,
                "-m",
                "pytest",
                "-q",
                "tests/test_portfolio.py::test_live_portfolio",
                "tests/test_harbor.py::test_live_harbor",
            ],
            check=True,
            env={**os.environ, **env, "HARBOR_HOME": str(HOME), "HARBOR_LIVE": "1"},
        )
        audit(work, key)
        verify_bank(ORIGINAL)
        tmp = work / "promoted"
        tmp.write_text(work.name)
        tmp.replace(HOME / "active")
        print("Verified active release", key, flush=True)
    except BaseException:
        if changed:
            compose(
                old,
                previous,
                "up",
                "-d",
                "--no-build",
                "--force-recreate",
                "ontology",
                "semantic",
            )
            wait_ready()
        raise


if __name__ == "__main__":
    os.umask(0o077)
    HOME.mkdir(mode=0o700, exist_ok=True, parents=True)
    with (HOME / "deploy.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        deploy()
