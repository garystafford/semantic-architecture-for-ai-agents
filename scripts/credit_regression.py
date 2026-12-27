"""Functional regression using prior accepted plans on their own five-source populations.

Only plan inputs go to the service. The host compares pages with saved outputs.
Requires an existing full3 archive. No model calls, prompt replay or study grading.
"""

import asyncio
import gzip
import json
import os
import secrets
import subprocess
import tempfile
from pathlib import Path

from esi.integrity import sha
from harbor.contract import require
from harbor.native import root
from scripts.verify_runtime import check_bundle


async def verify(home, artifact):
    from demo.analyst import Client

    questions = json.loads((home / "questions.json").read_text())
    results = {}

    async def one(case, channel):
        key = case + "." + channel
        q = questions[case]
        if q["role"] not in (
            "analyst",
            "retail",
            "combined",
            "scenario",
        ) or case.startswith(("U1.", "U2.", "U4.")):
            results[key] = "separate access or lifecycle test"
            return
        path = home / "audit" / (key + ".json.gz")
        repair = home.parent / "repair2" / "audit" / path.name
        if repair.exists():
            path = repair
        if not path.exists():
            results[key] = "no archived job"
            return
        with gzip.open(path) as f:
            archived = json.load(f)
        plan = json.loads(archived["plan"])
        require(plan["release"] == q["release"], "unexpected archived release")
        c = Client(q["role"], channel=channel)
        j = await c.call("query", plan=plan, idempotency_key=secrets.token_hex(16))
        require("ticket" in j, key + str(j)[:180])
        d = await c.result(j["ticket"])
        if archived["state"] == "failed":
            matched = d.get("state") == "failed" and d.get("error") == archived["error"]
        else:
            expected = [
                {k: v for k, v in r.items() if not k.startswith("_")}
                for r in archived["result"]["rows"]
            ]
            rows = list(d.get("rows", []))
            while d.get("next"):
                d = await c.call("page", ticket=j["ticket"], cursor=d["next"])
                rows.extend(d["rows"])
            matched = "rows" in d and rows == expected
        results[key] = "matched" if matched else "different"
        if not matched:
            print(key, "different", str(d.get("error"))[:120], flush=True)

    try:
        for i, case in enumerate(questions):
            await asyncio.gather(*(one(case, ch) for ch in ("REST", "MCP")))
            if i % 25 == 0:
                print("checked through", case, flush=True)
    finally:
        artifact.write_text(json.dumps(results, indent=2, sort_keys=True))
        from collections import Counter

        print(Counter(results.values()), flush=True)
    require("different" not in results.values(), "page mismatch")


def main():
    import sys

    os.umask(0o077)
    base = root().resolve()
    home = base / "full3"
    bundle = home / "bundles/full"
    meta = check_bundle(bundle)
    config = dict(
        line.split("=", 1) for line in (base / "credit2.env").read_text().splitlines()
    )
    project = "hc-regression-" + secrets.token_hex(4)
    artifact = Path(sys.argv[1])
    require(not artifact.exists(), "use a fresh evidence path")
    # A separate job store and private graph. No changes to prior grants or data.
    config.update(
        HC16_HOME=str(home),
        APP_BUNDLE="full",
        COMPOSE_PROJECT_NAME=project,
        PLATFORM_VOLUME_PROJECT=project,
        GRAPH_VERSION=meta["graph"],
        MANIFEST_ID=sha(bundle / "manifest.json"),
        HC16_PORT="18109",
    )
    os.environ.update(config)
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        readers = folder / "readers.json"
        users = [
            release + "_" + system
            for release in meta["releases"]
            for system in ["kyc", "core", "lending", "risk", "trading"]
        ]
        readers.write_text(
            json.dumps(
                {user: (home / "secrets" / user).read_text().strip() for user in users}
            )
        )
        spec = folder / "compose.yaml"
        spec.write_text(
            Path("compose.knowledge-platform.yaml")
            .read_text()
            .replace(
                "${HC16_HOME:?}/secrets/readers-${MANIFEST_ID:?}.json", str(readers)
            )
        )
        cmd = [
            "docker",
            "compose",
            "--project-directory",
            str(Path.cwd()),
            "-p",
            project,
            "-f",
            str(spec),
        ]
        try:
            subprocess.run(
                cmd
                + ["up", "-d", "--no-build", "--pull", "never", "--wait", "semantic"],
                check=True,
            )
            asyncio.run(verify(home, artifact))
        finally:
            subprocess.run(cmd + ["down", "--volumes"], check=True)


if __name__ == "__main__":
    main()
