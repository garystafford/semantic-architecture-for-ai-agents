"""Local full-book promotion and rollback rehearsal. No baseline volumes are deleted."""

import fcntl
import json
import os
import shutil
import subprocess
import sys
import threading
from datetime import datetime, timezone
from pathlib import Path
from secrets import token_hex

from esi.harbor.book_source import TABLES, ensure
from esi.harbor.full import full_definition
from esi.harbor.full_source import READER
from esi.harbor.release import release
from esi.harbor.source import BASE, canonical, digest, sha, verify_bank
from scripts.full_publish import verified
from scripts.full_release import BOOK, ROOT
from scripts.portfolio_deploy import (
    BASE_ID,
    BASELINE,
    COMPOSE,
    CONFIG,
    HOME,
    ORIGINAL,
    PROJECT,
    compose,
    docker,
    inspect,
    populate,
    prior_config,
    wait_ready,
)


def now():
    return datetime.now(timezone.utc).isoformat()


def prepare(work, previous):
    verify_bank(ORIGINAL)
    seal = verified()
    folder = ROOT / (ROOT / "published").read_text().strip()
    receipt = json.loads((folder / "ready.json").read_text())
    hashes = json.loads((folder / "inputs.json").read_text())
    ensure(receipt["graph"] == digest(hashes), "Publication receipt mismatch")
    for k, path in {
        "Harbor.java": "harbor",
        "Portfolio.java": "harbor",
        "finance.ttl": "esi",
        "fibo.ttl": "esi",
        "publish.ttl": "esi/harbor",
        "portfolio.ttl": "esi/harbor",
        "rows.jsonl": folder,
    }.items():
        ensure(hashes[k] == sha(Path(path) / k), "Graph inputs changed")
    ensure(all(seal[k] == receipt[k] for k in ("manifest", "index")), "Mixed book")
    original = BASELINE / "verified" / BASE_ID
    graph = (original / "validated").read_text().strip()
    group = json.loads((original / "state" / (BASE_ID + ".json")).read_text())
    ensure(
        digest(group) == BASE_ID and graph == previous["GRAPH_ID"] == group["graph"],
        "Meridian receipt mismatch",
    )
    bundle = release(BASELINE, graph)
    ensure(group["extract"] == bundle["extract"], "Meridian data changed")
    bundle["portfolio"] = {k: receipt[k] for k in ("graph", "index", "manifest")}
    bundle["portfolio"]["definition"] = full_definition()
    bundle["issued_at"] = now()
    key = digest(bundle)
    (work / "current").write_text(
        canonical({"id": key, "at": now(), "epoch": token_hex(16)})
    )
    (work / (key + ".json")).write_text(canonical(bundle))
    env = {
        "BUNDLE": key,
        "GROUP_VOLUME": PROJECT + "_harbor-tdb",
        "GRAPH_ID": graph,
        "BOOK_ID": receipt["graph"],
        "BOOK_VOLUME": "hc-" + receipt["graph"] + "-book",
    }
    (work / "compose.env").write_text(
        "".join(k + "=" + v + "\n" for k, v in env.items())
    )
    shutil.copyfile(COMPOSE, work / COMPOSE.name)
    compose(COMPOSE, env, "config", "--quiet")
    compose(COMPOSE, env, "build", "semantic")
    docker(
        "image",
        "tag",
        "harbor-book-ontology:" + receipt["graph"],
        "harbor-book-ontology:" + key,
    )
    image = "harbor-book-semantic:" + key
    vols = {k: "hc-" + key + "-" + k for k in ["inputs", "key", "readers", "audit"]}
    existing = set(docker("volume", "ls", "-q", capture=True).splitlines())
    ensure(
        not existing.intersection(vols.values())
        and {env["GROUP_VOLUME"], env["BOOK_VOLUME"]} <= existing,
        "Unexpected volumes",
    )
    for vol in vols.values():
        docker("volume", "create", vol)
    readers = {
        prefix + s: CONFIG / (prefix + s + ".secret")
        for prefix in ("study4_", READER)
        for s in set(TABLES.values())
    }
    readers.update(graph=HOME / "graph", service=HOME / "service")
    ensure(
        all(
            p.stat().st_mode & 0o077 == 0
            for p in [*readers.values(), HOME / "tokens.json"]
        ),
        "Unsafe credential location",
    )
    populate(vols["key"], image, {"graph": HOME / "graph"})
    populate(vols["readers"], image, readers)
    populate(
        vols["inputs"],
        image,
        {
            "state/current": work / "current",
            "state/" + key + ".json": work / (key + ".json"),
            "inventory.sqlite": BASELINE / "extract/inventory.sqlite",
            "tokens.json": HOME / "tokens.json",
            **{"bank/" + name: ORIGINAL / name for name in BASE["bank"]},
            **{
                "book/" + name: BOOK / name
                for name in ("manifest.json", "resolution.sqlite")
            },
        },
    )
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
    return env


def check(work, env, transport):
    common = {
        **os.environ,
        **env,
        "HARBOR_HOME": str(HOME),
        "HARBOR_LIVE": "1",
        "FULL_WORK": str(work),
    }
    cmd = [
        sys.executable,
        "-m",
        "pytest",
        "-q",
        "-x",
        "tests/test_harbor.py::test_live_harbor",
    ]
    if transport == "rollback":
        cmd.append("tests/test_portfolio.py::test_live_portfolio")
    else:
        cmd.append("tests/test_full.py::test_full_live")
        common.update(HARBOR_FULL_LIVE="1", TRANSPORT=transport)
    subprocess.run(cmd, env=common, check=True)


def stats(work, stop):
    with (work / "stats.jsonl").open("x") as f:
        while not stop.is_set():
            try:
                s = docker(
                    "stats",
                    "--no-stream",
                    "--format",
                    "{{json .}}",
                    PROJECT + "-ontology-1",
                    PROJECT + "-semantic-1",
                    capture=True,
                )
            except subprocess.CalledProcessError:
                # One or both names can be absent during a service recreation.
                print(canonical({"at": now(), "containers": []}), file=f, flush=True)
                stop.wait(2)
                continue
            print(
                canonical(
                    {
                        "at": now(),
                        "containers": [json.loads(line) for line in s.splitlines()],
                    }
                ),
                file=f,
                flush=True,
            )
            stop.wait(8)


def deploy():
    work = ROOT / datetime.now(timezone.utc).strftime("release-%Y%m%dT%H%M%S%f")
    work.mkdir()
    print(work, flush=True)
    old, previous = prior_config()
    ensure(
        previous["BUNDLE"]
        == "224988a8dbde0f9ee205866eb93c9a18ca6d32432a35b77f336b040d6de4be8f",
        "Unexpected rollback target",
    )
    for name in ("semantic", "ontology"):
        ensure(
            inspect(name, "Config.Image")
            == "harbor-book-" + name + ":" + previous["BUNDLE"],
            "Unexpected running release",
        )
    ensure((ROOT / "independent.json").is_file(), "Inventory required")
    env = prepare(work, previous)

    def activate(config, values, reason):
        print(now(), reason, values["BUNDLE"], flush=True)
        compose(
            config,
            values,
            "up",
            "-d",
            "--no-build",
            "--force-recreate",
            "ontology",
            "semantic",
        )
        wait_ready()
        for service in ("semantic", "ontology"):
            mounts = inspect(service, "Mounts")
            ensure(
                all(r["Type"] in {"tmpfs", "volume"} for r in mounts),
                "Unexpected host mount",
            )
            prefix = "hc-" + values["BUNDLE"] + "-"
            expected = (
                {
                    "/books": values.get("BOOK_VOLUME", prefix + "book"),
                    "/tdb": values["GROUP_VOLUME"],
                    "/run/secrets": prefix + "key",
                }
                if service == "ontology"
                else {
                    "/release": prefix + "inputs",
                    "/run/secrets": prefix + "readers",
                    "/audit": prefix + "audit",
                }
            )
            ensure(
                {r["Destination"]: r["Name"] for r in mounts if r["Type"] == "volume"}
                == expected,
                "Wrong release volume",
            )
            ensure(
                all(
                    not r["RW"]
                    for r in mounts
                    if r["Destination"] in {"/release", "/run/secrets"}
                ),
                "Writable credentials",
            )
            (work / (reason + "-" + service + ".json")).write_text(canonical(mounts))
        with (work / "activations.jsonl").open("a") as stream:
            print(
                canonical({"at": now(), "release": values["BUNDLE"], "step": reason}),
                file=stream,
            )

    stop = threading.Event()
    collector = threading.Thread(target=stats, args=(work, stop), daemon=True)
    current = None
    try:
        for transport in ["REST", "rollback", "MCP"]:
            current = transport
            if transport == "rollback":
                activate(old, previous, transport)
                check(work, previous, transport)
            else:
                activate(COMPOSE, env, transport)
                if transport == "REST":
                    collector.start()
                check(work, env, transport)
            print(now(), "Checks passed", transport, flush=True)
        docker("cp", PROJECT + "-semantic-1:/audit", work / "audit")
        from scripts.full_audit import reconcile

        reconcile(work)
        verify_bank(ORIGINAL)
        marker = work / "promoted"
        marker.write_text(work.name)
        marker.replace(ROOT / "active")
        print("Verified active release", env["BUNDLE"], flush=True)
    except BaseException:
        if current != "rollback":
            try:
                docker("cp", PROJECT + "-semantic-1:/audit", work / "failed-audit")
                for name in ["semantic", "ontology"]:
                    docker("logs", "--tail", "25", PROJECT + "-" + name + "-1")
            finally:
                activate(old, previous, "restored")
        raise
    finally:
        stop.set()
        if collector.is_alive():
            collector.join()


if __name__ == "__main__":
    os.umask(0o077)
    with (HOME / "deploy.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        deploy()
