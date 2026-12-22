"""Preserve and check the actual job audit blobs before expiry, limited to this validation."""

import gzip
import hashlib
import json
import os
import re
import sqlite3
import subprocess
import sys

from esi.harbor.source import sha
from hc16.contract import canonical, require
from scripts.h16_half_data import HOME
from scripts.h16_half_pin import pins

COLLECT = r"""
import sqlite3, json, sys, pathlib, base64
c=sqlite3.connect('file:/state/jobs.sqlite?mode=ro',uri=True)
c.row_factory=sqlite3.Row
for ticket in json.load(sys.stdin):
 r=c.execute('select id,state,session,version,done,n,error,checksum,channel,plan from jobs where id=?',(ticket,)).fetchone()
 if r:
  data=dict(r)
  if r['state']=='completed':
   data['blob']=base64.b64encode(pathlib.Path('/state',ticket+'.gz').read_bytes()).decode()
  print(json.dumps(data))
"""


def collect():
    import base64

    dest = HOME / "audit"
    dest.mkdir(mode=0o700, exist_ok=True)
    groups = {"harbor-half-v16-semantic-1": {}, "harbor-half-v16-fresh": {}}
    for path in (HOME / "ui").glob("*.json"):
        d = json.loads(path.read_text())
        target = (
            "harbor-half-v16-fresh"
            if d["tag"].startswith("U2.six.")
            else "harbor-half-v16-semantic-1"
        )
        for ev in d["events"]:
            o = ev.get("result", {})
            if ev["req"]["op"] == "ask" and o.get("ticket"):
                ticket = o["ticket"]
                require(re.fullmatch("[a-zA-Z0-9_-]{16,80}", ticket), "ticket")
                groups[target][ticket] = (
                    d["tag"],
                    ev["req"]["channel"],
                    ev["req"]["session"],
                )
    manifest = sha(HOME / "bundles/half/manifest.json")
    for container, mapping in groups.items():
        if not mapping:
            continue
        raw = subprocess.check_output(
            ["docker", "exec", "-i", container, "python", "-c", COLLECT],
            input=canonical(list(mapping)).encode(),
        )
        found = set()
        for line in raw.splitlines():
            job = json.loads(line)
            tag, channel, session = mapping[job["id"]]
            require(
                job["session"] == session
                and job["version"] == manifest
                and job["channel"].upper() == channel,
                "job mismatch",
            )
            if job["state"] == "completed":
                blob = gzip.decompress(base64.b64decode(job.pop("blob")))
                require(
                    hashlib.sha256(blob).hexdigest() == job["checksum"], "job checksum"
                )
                job["result"] = json.loads(blob)
            path = dest / (tag + ".json.gz")
            if path.exists():
                with gzip.open(path, "rt") as stream:
                    require(json.load(stream) == job, "audit drift")
            else:
                with gzip.open(path, "xt") as stream:
                    stream.write(canonical(job))
            found.add(job["id"])
        require(found == set(mapping), "absent job")
        print(container, len(found))


def preflight():
    require(pins() == json.loads((HOME / "freeze.json").read_text()), "preflight drift")
    with sqlite3.connect(HOME / "cost.sqlite") as db:
        usage = db.execute(
            "select tag,model,effort,stage,reserved,estimated from calls"
        ).fetchall()
    expected = json.loads((HOME.parent / "private/half-oracle.json").read_text())[
        "F8.approved"
    ]["values"]
    manifest = sha(HOME / "bundles/half/manifest.json")
    receipt = {
        "frozen": sha(HOME / "freeze.json"),
        "manifest": manifest,
        "channels": {},
    }
    for channel in ("REST", "MCP"):
        tag = "F8.approved." + channel
        path = HOME / "ui" / (tag + ".json")
        log = json.loads(path.read_text())
        audit = HOME / "audit" / (tag + ".json.gz")
        with gzip.open(audit, "rt") as stream:
            job = json.load(stream)
        result = job["result"]
        s = result["summary"]
        require(
            s["release"]
            == json.loads((HOME / "questions.json").read_text())["F8.approved"][
                "release"
            ]
            and s["starting_rows"] >= 1
            and s["status"] == "complete",
            "scope",
        )
        sources = {x[0] for x in result["audit"]}
        require(
            sources == {"kyc", "lending", "core", "trading", "risk", "Fuseki"},
            "sources",
        )
        require(
            any(
                x[0] == "Fuseki" and "controlsDirectly+" in x[1]
                for x in result["audit"]
            ),
            "closure",
        )
        for t in ["accounts", "lines", "limits", "parties", "fx"]:
            require(
                any(
                    x[1] == t and x[3][0] > 0
                    for x in result["audit"]
                    if x[0] != "Fuseki"
                ),
                "missing source rows " + t,
            )
        require(not log["errors"] and len(log["views"]) == 2, "ui")
        calls = {
            x["req"]["op"]: x["result"]
            for x in log["events"]
            if x["req"]["channel"] == channel
        }
        plan = calls["ask"]["plan"]
        require(
            plan["source"] == "groups"
            and plan["subjects"] == ["P"]
            and calls["ask"]["ticket"] == job["id"],
            "plan",
        )
        row = calls["page"]["rows"][0]
        require(
            {v: row[k] for k, v in plan["select"].items()}
            == {
                "$gross_usd": expected["gross_usd"],
                "$undrawn_usd": expected["undrawn_usd"],
                "$limit_usd": expected["approved_cap_usd"],
            },
            "answer",
        )
        a = calls["assess"]
        require(
            a["hypothetical_usd"] == expected["hypothetical_gross_usd"]
            and a["breach"] is True
            and a["headroom_usd"] == -1
            and a["reduction_usd"] == 2,
            "assessment",
        )
        require(
            all(str(v) in log["views"][0]["text"] for v in row.values())
            and "113" in log["views"][1]["text"],
            "display",
        )
        require(
            any(x[0] == tag for x in usage)
            and all(
                x[1].startswith("gpt-6.2-sol") and x[2:4] == ("medium", "completed")
                for x in usage
            ),
            "model",
        )
        receipt["channels"][channel] = {
            "ui": sha(path),
            "audit": sha(audit),
            "sources": sorted(sources),
            "operations": len(result["audit"]),
        }
    receipt.update(
        verified=True,
        estimated_nanodollars=sum(x[5] for x in usage),
        uncached_nanodollars=sum(x[4] for x in usage),
    )
    with (HOME / "preflight-verified.json").open("x") as handle:
        handle.write(canonical(receipt))
    print("verified", receipt["estimated_nanodollars"])


if __name__ == "__main__":
    os.umask(0o077)
    if "--collect" in sys.argv:
        collect()
    if "--preflight" in sys.argv:
        preflight()
