"""Run the 54 original controls omitted by credit_regression, on isolated local services."""

import argparse
import gzip
import hashlib
import ipaddress
import json
import os
import re
import secrets
import subprocess
import tempfile
import threading
import time
from contextlib import ExitStack
from pathlib import Path

import httpx
import uvicorn

from esi.integrity import sha
from harbor.contract import FIELDS, canonical, digest, require
from harbor.native import fingerprint, root
from scripts.access import ADMIN
from scripts.scenario_cases import observations
from scripts.source_proof import Proof
from scripts.publish_graph import ReplayedPacket, verify
from scripts.verify_runtime import check_bundle

ROLES = ["analyst", "retail", "relationship", "aggregate", "aggregate2", "scenario"]
PORT = int(os.getenv("CREDIT_TEST_PORT", "18154"))


def read(p):
    return json.loads(p.read_text())


def save(p, data):
    with p.open("x") as f:
        json.dump(data, f, indent=2, sort_keys=True)


def inventory(home, case, expected):
    family, variant = case.split(".")
    folder = home.parent / "private" / "contrasts2" / family
    entry = read(folder / "manifest.json")[variant]
    with gzip.open(folder / (variant + ".json.gz")) as f:
        packet = json.load(f)
    require(
        digest(packet)
        == entry["digest"]
        == expected["variant_digest"]
        == digest(observations(family, variant)),
        "unexpected test source",
    )
    control = entry["expected_inventory"]
    mismatch = [
        name
        for name, fields in FIELDS.items()
        if packet[name] is None
        or fingerprint([tuple(row[k] for k in fields) for row in packet[name]])
        != control[name]
    ]
    rejection = None
    receipt = None
    try:
        verify(packet, issued=control)
        if not mismatch:
            Proof("offline", {}).observe(packet)
    except ReplayedPacket as exc:
        receipt = exc.receipt
        rejection = str(exc)
    except ValueError as exc:
        rejection = str(exc)
    reason = (
        "posting references missing account"
        if case == "P2.substitution"
        else expected["rejection"]
    )
    ok = (
        bool(mismatch or rejection)
        and mismatch == expected["control_mismatches"]
        and rejection == reason
    )
    if case == "P3.replay":
        ok = (
            ok
            and receipt == read(home / "inventory-receipts.json")[case]
            and receipt["additional_contributions"] == 0
        )
    return {
        "passed": ok,
        "actual_rejection": rejection,
        "inventory_mismatches": mismatch,
        "receipt": receipt,
        "source": digest(packet),
    }


def cases(home):
    q = read(home / "questions.json")
    index = read(home / "index.json")
    chosen = {
        k: v
        for k, v in q.items()
        if v.get("blocked")
        or k.startswith(("U1.", "U2.", "U4."))
        or k in ("I2.same_name", "R1.near_name", "R4.same_name", "P4.nonmatch")
    }
    require(len(chosen) == 54 and len(q) == 231, "case inventory")
    checks = {
        k: inventory(home, k, index[k]) for k, v in chosen.items() if not v["release"]
    }
    require(len(checks) == 21, "publication cases")
    for k, row in checks.items():
        chosen[k]["release"] = "h16h" + row["source"][:9]
    return chosen, checks


def run(*args, data=None):
    return subprocess.check_output(args, input=data, text=True).strip()


def validation_networks(cidr, index):
    """Give each concurrent test publication its own set of Compose bridges."""
    pool = ipaddress.IPv4Network(cidr)
    require(
        pool.prefixlen == 24
        and any(
            pool.subnet_of(ipaddress.IPv4Network(block))
            for block in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
        ),
        "CREDIT_TEST_SUBNET must be a private IPv4 /24",
    )
    blocks = list(pool.subnets(new_prefix=28))
    names = ("private", "analyst", "local")
    start = index * len(names)
    require(0 <= start <= len(blocks) - len(names), "test network pool exhausted")
    return {
        name: {"ipam": {"config": [{"subnet": str(blocks[start + i])}]}}
        for i, name in enumerate(names)
    }


class Replica:
    def __init__(self, base, folder, out, bundles=None):
        self.project = "credit-check-" + secrets.token_hex(6)
        self.name = self.project + "-semantic"
        self.home = base if bundles else base / "full3"
        self.bundles = bundles or {}
        self.out = out
        self.folder = folder
        self.state = None
        self.volumes = set()
        self.projects = {}
        self.running = False
        self.tag = read_env(base / "credit2.env")
        self.frozen = False
        self.history = []
        self.build = self.tag["BUILD_ID"]
        self.image = "knowledge-platform-semantic:" + self.build
        require(
            run(
                "docker",
                "inspect",
                "harbor-credit2-semantic-1",
                "--format",
                "{{.Config.Image}}",
            )
            == self.image,
            "2.0 runtime image changed",
        )
        require(
            run("docker", "image", "inspect", self.image, "--format", "{{.Id}}")
            == run(
                "docker",
                "inspect",
                "harbor-credit2-semantic-1",
                "--format",
                "{{.Image}}",
            ),
            "deployed image mismatch",
        )

        # A validation run can target a separately built candidate without
        # replacing the installed application or its image tags.
        candidate = os.getenv("CREDIT_TEST_BUILD")
        if candidate:
            require(re.fullmatch(r"[a-z0-9][a-z0-9_.-]{0,63}", candidate), "image tag")
            self.build = candidate
            self.image = "knowledge-platform-semantic:" + candidate
            self.tag.update(BUILD_ID=candidate, GRAPH_BUILD=candidate)
        self.image_id = run("docker", "image", "inspect", self.image, "--format", "{{.Id}}")

    def compose(self, bundle, *args):
        cmd, env = self.projects[bundle]
        return subprocess.check_output([*cmd, *args], env=env, text=True).strip()

    def ontology(self, bundle):
        path = self.home / "bundles" / self.bundles.get(bundle, bundle)
        meta = check_bundle(path)
        require(
            not (meta.get("credit_releases") or "credit_catalog" in meta)
            or "knowledge" in meta,
            f"{path.name} predates versioned definitions. Republish the test bundle first.",
        )
        readers = self.folder / (bundle + ".json")
        users = [
            n + "_" + s
            for n in meta["releases"]
            for s in ("kyc", "core", "risk", "trading", "lending")
        ]
        save(
            readers, {k: (self.home / "secrets" / k).read_text().strip() for k in users}
        )
        spec = self.folder / (bundle + ".yaml")
        spec.write_text(
            Path("compose.knowledge-platform.yaml")
            .read_text()
            .replace(
                "${HC16_HOME:?}/secrets/readers-${MANIFEST_ID:?}.json", str(readers)
            )
        )
        project = self.project + "-" + bundle
        env = dict(os.environ)
        env.update(self.tag)
        env.update(
            HC16_HOME=str(self.home),
            COMPOSE_PROJECT_NAME=project,
            PLATFORM_VOLUME_PROJECT=project,
            PLATFORM_VOLUMES_EXTERNAL="false",
            HC16_PORT=str(PORT),
            MANIFEST_ID=sha(path / "manifest.json"),
            APP_BUNDLE=self.bundles.get(bundle, bundle),
            GRAPH_VERSION=meta["graph"],
        )
        overlay = []
        if cidr := os.getenv("CREDIT_TEST_SUBNET"):
            extra = self.folder / (bundle + "-networks.json")
            save(extra, {"networks": validation_networks(cidr, len(self.projects))})
            overlay = ["-f", str(extra)]
        self.projects[bundle] = (
            [
                "docker",
                "compose",
                "--project-directory",
                str(Path.cwd()),
                "-p",
                project,
                "-f",
                str(spec),
                *overlay,
            ],
            env,
        )
        self.compose(
            bundle, "up", "-d", "--no-build", "--pull", "never", "--wait", "ontology"
        )
        graph = self.compose(bundle, "ps", "-q", "ontology")
        tag = "knowledge-platform-ontology:" + self.tag["GRAPH_BUILD"]
        require(
            run("docker", "inspect", graph, "--format", "{{.Image}}")
            == run("docker", "image", "inspect", tag, "--format", "{{.Id}}"),
            "graph image mismatch",
        )
        return graph

    def ready(self):
        expected = self.projects[self.bundle][1]["MANIFEST_ID"]
        # Loading the retained graph can take several minutes on Docker Desktop.
        # Bound startup separately from query time and surface dead services early.
        deadline = time.monotonic() + 600
        inspect_at = 0
        with httpx.Client(trust_env=False, timeout=3) as http:
            while time.monotonic() < deadline:
                if time.monotonic() >= inspect_at:
                    for container in (self.name, self.graph):
                        state = run(
                            "docker", "inspect", container, "--format", "{{.State.Status}}"
                        )
                        require(state == "running", f"{container} is {state} during startup")
                    inspect_at = time.monotonic() + 15
                try:
                    d = http.get(f"http://127.0.0.1:{PORT}/ready").json()
                    if d.get("ready"):
                        require(d["manifest"] == expected, "wrong service version")
                        return expected
                except httpx.HTTPError:
                    pass
                time.sleep(1)
        raise RuntimeError(f"{self.name} did not become ready within ten minutes")

    def stop(self):
        if self.frozen:
            self.admin("resume")
        if self.running:
            run("docker", "rm", "-f", self.name)
            self.running = False

    def start(self, bundle="full"):
        self.stop()
        self.bundle = bundle
        if bundle not in self.projects:
            self.graph = self.ontology(bundle)
        if bundle == "full":
            self.state = self.project + "-jobs-" + str(len(self.volumes))
            self.volumes.add(self.state)
        self.compose(
            bundle,
            "run",
            "--no-deps",
            "-d",
            "--name",
            self.name,
            "-p",
            f"127.0.0.1:{PORT}:8000",
            "-v",
            self.state + ":/state",
            "semantic",
        )
        self.running = True
        require(
            run("docker", "inspect", self.name, "--format", "{{.Image}}") == self.image_id,
            "validation image mismatch",
        )
        mounts = json.loads(
            run("docker", "inspect", self.name, "--format", "{{json .Mounts}}")
        )
        require(
            [m["Name"] for m in mounts if m["Destination"] == "/state"] == [self.state],
            "wrong job volume",
        )
        return self.ready()

    def admin(self, op):
        self.history.append([op, self.state, time.time()])
        if op == "fresh":
            return self.start()
        if op == "successor":
            return self.start("next")
        if op in ("expire-totals", "restore-totals"):
            role = "aggregate"
            op = "revoke" if op == "expire-totals" else "restore"
        elif op in ("scope", "revoke", "restore"):
            role = "relationship" if op == "scope" else "analyst"
        else:
            role = None
        if role:
            user = hashlib.sha256(
                (self.home / "secrets" / ("user-" + role)).read_text().strip().encode()
            ).hexdigest()
            q = read(self.out / "questions.json")["U1.scoped"]
            return run(
                "docker",
                "exec",
                "-i",
                self.name,
                "python",
                "-c",
                ADMIN,
                data=canonical(
                    {
                        "who": user,
                        "action": op,
                        "release": q["release"],
                        "roots": [q["subject"]],
                    }
                ),
            )
        if op == "hold-running":
            # Only delay the isolated graph after the real worker has started.
            with subprocess.Popen(
                ["docker", "exec", self.name, "python", "-u", "-c", WATCH],
                text=True,
                stdout=subprocess.PIPE,
            ) as watcher:
                jid = watcher.stdout.readline().strip()
                if jid:
                    self.admin("pause")
                return jid
        if op == "resume" and not self.frozen:
            return False
        if op in ("pause", "resume"):
            run("docker", "pause" if op == "pause" else "unpause", self.graph)
            self.frozen = op == "pause"
            return self.frozen
        if op == "restart":
            run("docker", "kill", self.name)
            run("docker", "start", self.name)
            if self.frozen:
                self.admin("resume")
            return self.ready()
        if op == "jobs":
            return json.loads(
                run("docker", "exec", self.name, "python", "-c", JOB_CHECK)
            )
        raise ValueError(op)

    def close(self):
        self.stop()
        for bundle in self.projects:
            self.compose(bundle, "down", "--volumes")
        for vol in sorted(self.volumes):
            if (
                run("docker", "volume", "ls", "--filter", "name=^" + vol + "$", "-q")
                == vol
            ):
                run("docker", "volume", "rm", vol)
        save(self.out / "replicas.json", {"image": self.image, "events": self.history})


WATCH = """
import sqlite3,time
db=sqlite3.connect('file:/state/jobs.sqlite?mode=ro',uri=True,isolation_level=None)
start=time.monotonic()
while time.monotonic()-start<60:
    row=db.execute("SELECT id FROM jobs WHERE state='running'").fetchone()
    if row:
        print(row[0])
        break
    time.sleep(.005)
"""

JOB_CHECK = """
from pathlib import Path
import sqlite3,json
db=sqlite3.connect('file:/state/jobs.sqlite?mode=ro',uri=True)
print(json.dumps({k:[s,bool(c),n,Path('/state/'+k+'.gz').exists(),db.execute('select count(*) from pages where job=?',(k,)).fetchone()[0]] for k,s,c,n in db.execute('select id,state,checksum,done from jobs')}))
"""


def read_env(path):
    return dict(line.split("=", 1) for line in path.read_text().splitlines())


def host(role, port, folder, *, meter=None):
    from demo.analyst import app_for

    server = uvicorn.Server(
        uvicorn.Config(
            app_for(role, port, audit_path=folder, meter=meter),
            host="127.0.0.1",
            port=port,
            log_level="warning",
        )
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(120):
        if server.started:
            return server
        time.sleep(0.05)
    raise RuntimeError("Could not start local analyst")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    parser.add_argument("subset", nargs="*")
    args = parser.parse_args()
    subsets = {
        "blocked",
        "lookup",
        "roles",
        "privacy",
        "jobs",
        "active",
        "rollover",
        "repeat",
    }
    if set(args.subset) - subsets or {"active", "jobs"} <= set(args.subset):
        parser.error(f"Choose among {sorted(subsets)}. Jobs already includes active.")
    os.umask(0o077)
    base = root().resolve()
    home = base / "full3"
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=False)
    q, bad = cases(home)
    save(out / "inventory.json", bad)
    print(
        "Publication checks",
        sum(x["passed"] for x in bad.values()),
        "/",
        len(bad),
        flush=True,
    )
    require(all(x["passed"] for x in bad.values()), "publication rejection mismatch")
    save(out / "questions.json", q)
    os.environ.update(
        HC16_HOME=str(home),
        HC16_PORT=str(PORT),
        HC16_VALIDATION="0",
        HC16_PROVIDER="ollama-validation",
        HC16_PAID_ENABLED="0",
    )
    with tempfile.TemporaryDirectory() as tmp, ExitStack() as stack:
        replica = Replica(base, Path(tmp), out)
        stack.callback(replica.close)
        print("Isolated service", replica.start(), flush=True)
        replica.admin("scope")
        for i, role in enumerate(ROLES):
            server = host(role, PORT + 1 + i, out / "host")
            stack.callback(setattr, server, "should_exit", True)
        env = dict(os.environ)
        env.setdefault(
            "NODE_PATH",
            str(
                Path.home()
                / ".cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules"
            ),
        )
        with subprocess.Popen(
            ["node", "scripts/credit_controls.cjs", str(out), str(home), *args.subset],
            env=env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
        ) as browser:
            try:
                for line in browser.stdout:
                    request = json.loads(line)
                    result = replica.admin(request["op"])
                    browser.stdin.write(json.dumps(result) + "\n")
                    browser.stdin.flush()
            finally:
                browser.stdin.close()
            require(browser.wait() == 0, "browser control failures")


if __name__ == "__main__":
    main()
