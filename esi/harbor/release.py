"""Build immutable graph inputs offline. Promotion switches a single release pointer."""

import argparse
import json
import os
import re
import secrets
import sqlite3
from contextlib import closing
from datetime import date, datetime, timezone
from itertools import zip_longest
from pathlib import Path

from .contracts import registry
from .source import BASE, DAY, HERE, canonical, digest, sha

REFERENCE = json.loads((HERE / "reference.json").read_text())
POLICY = BASE["bank"]["resolution.sqlite"]
ROOT = HERE.parent.parent
GRAPH_FILES = ("finance.ttl", "fibo.ttl", "publish.ttl", "rows.jsonl", "Harbor.java")
REASONER = "Jena 5.4.0 OWLMicroFBRuleReasoner"


def inventory(path):
    return sqlite3.connect(path.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)


def disposition(row):
    start, end = row["valid_from"], row["valid_until"]
    if (
        date.fromisoformat(start).isoformat() != start
        or end
        and (date.fromisoformat(end).isoformat() != end or end < start)
    ):
        raise ValueError("Invalid interval")
    if row["right"] not in REFERENCE["right"] or not 0 <= row["stake_bp"] <= 10000:
        raise ValueError("Invalid right or stake")
    if start > DAY:
        return "future"
    if end and end < DAY:
        return "expired"
    return "active" if row["right"] == "control" else "minority"


def rows(inv):
    ids = set()
    for (blob,) in inv.execute("SELECT kyc FROM records WHERE t='parties' ORDER BY k"):
        p = json.loads(blob)
        for field in ("industry", "jurisdiction"):
            if p[field] not in REFERENCE[field]:
                raise ValueError("Unknown classification")
        ids.add(p["_id"])
        yield [
            "Party",
            {**p, "aliases": canonical(p["aliases"]), "is_parent": str(p["is_parent"])},
        ]
    for (blob,) in inv.execute(
        "SELECT kyc FROM records WHERE t='ownership' ORDER BY k"
    ):
        e = json.loads(blob)
        if e["holder"] not in ids or e["investee"] not in ids:
            raise ValueError("Unknown edge endpoint")
        yield [
            "Edge",
            {**e, "stake_bp": str(e["stake_bp"]), "disposition": disposition(e)},
        ]
    for d, i, k, r in inv.execute(
        "SELECT d,id,party,reason FROM links WHERE status='matched' ORDER BY d,id"
    ):
        if k not in ids:
            raise ValueError("Unresolved link")
        yield [
            "Identity",
            {"directory": d, "_id": i, "party": k, "policy": POLICY, "reason": r},
        ]
    for scheme, codes in REFERENCE.items():
        if not codes or len(set(codes)) != len(codes):
            raise ValueError("Invalid code list")
        for code in codes:
            yield ["Code", {"_id": code, "scheme": scheme, "close": DAY}]


def reconcile(inv, staged):
    """Compare source-grain keys and complete values in both directions, in canonical order."""
    expected = inv.execute(
        """SELECT 'Party',kyc FROM records WHERE t='parties' ORDER BY k"""
    )

    def source():
        for kind, blob in expected:
            yield kind, json.loads(blob)
        for (blob,) in inv.execute(
            "SELECT kyc FROM records WHERE t='ownership' ORDER BY k"
        ):
            yield "Edge", json.loads(blob)
        for row in inv.execute(
            "SELECT d,id,party,reason FROM links WHERE status='matched' ORDER BY d,id"
        ):
            yield (
                "Identity",
                dict(zip(["directory", "_id", "party", "reason"], row), policy=POLICY),
            )
        for scheme, codes in REFERENCE.items():
            for code in codes:
                yield "Code", {"_id": code, "scheme": scheme, "close": DAY}

    for actual, original in zip_longest(staged, source()):
        if not actual or not original:
            raise ValueError("Missing or extra projection")
        kind, data = actual
        record = data.copy()
        if kind == "Party":
            record["aliases"] = json.loads(record["aliases"])
            record["is_parent"] = {"True": True, "False": False}[record["is_parent"]]
        elif kind == "Edge":
            record["stake_bp"] = int(record["stake_bp"])
            if record.pop("disposition") != disposition(original[1]):
                raise ValueError("Wrong disposition")
        if (kind, record) != original:
            raise ValueError("Changed or omitted " + kind)


def implementation():
    paths = [
        p for p in (ROOT / "esi").rglob("*") if p.suffix in {".py", ".ttl", ".json"}
    ]
    paths.extend(
        ROOT / name
        for name in [
            "harbor/Harbor.java",
            "harbor/Portfolio.java",
            "compose.portfolio.yaml",
            "harbor/Dockerfile",
            "harbor/launch",
            "pyproject.toml",
            "compose.harbor.yaml",
        ]
    )
    return {str(p.relative_to(ROOT)): sha(p) for p in sorted(paths)}


def stage(home):
    extract = home / "extract"
    meta = json.loads((extract / "extract.json").read_text())
    db = extract / "inventory.sqlite"
    if meta["sources"] != BASE or meta["inventory"] != sha(db):
        raise ValueError("Inventory drift")
    out = home / ("stage-" + secrets.token_hex(6))
    out.mkdir()
    with closing(inventory(db)) as inv:
        with (out / "rows.jsonl").open("x") as stream:
            for item in rows(inv):
                print(canonical(item), file=stream)
        with (out / "rows.jsonl").open() as stream:
            reconcile(inv, map(json.loads, stream))
    for p in [
        HERE.parent / "finance.ttl",
        HERE.parent / "fibo.ttl",
        HERE / "publish.ttl",
        ROOT / "harbor/Harbor.java",
    ]:
        (out / p.name).write_bytes(p.read_bytes())
    hashes = {name: sha(out / name) for name in GRAPH_FILES}
    (out / "checksums").write_text(
        "".join(f"{value}  {key}\n" for key, value in hashes.items())
    )
    graph = digest(hashes)
    out.rename(home / graph)
    print(graph)


def settings(home):
    home.mkdir(parents=True, exist_ok=True)
    if not (home / "tokens.json").exists():
        (home / "tokens.json").write_text(
            canonical(
                {
                    k: secrets.token_urlsafe(32)
                    for k in json.loads((HERE / "grants.json").read_text())
                }
            )
        )
    for name in ("service", "graph"):
        if not (home / name).exists():
            (home / name).write_text(secrets.token_urlsafe(32))
    (home / "audit").mkdir(exist_ok=True)
    (home / "state").mkdir(exist_ok=True)


def release(home, graph):
    if not re.fullmatch("[0-9a-f]{64}", graph):
        raise ValueError("Invalid graph")
    path = home / graph
    if graph != digest({name: sha(path / name) for name in GRAPH_FILES}):
        raise ValueError("Graph drift")
    if any(
        sha(path / p.name) != sha(p)
        for p in [
            HERE.parent / "finance.ttl",
            HERE.parent / "fibo.ttl",
            HERE / "publish.ttl",
            ROOT / "harbor/Harbor.java",
        ]
    ):
        raise ValueError("Mismatched graph definitions")
    meta = json.loads((home / "extract/extract.json").read_text())
    if meta["sources"] != BASE or meta["inventory"] != sha(
        home / "extract/inventory.sqlite"
    ):
        raise ValueError("Source drift")
    with (
        closing(inventory(home / "extract/inventory.sqlite")) as inv,
        (path / "rows.jsonl").open() as stream,
    ):
        reconcile(inv, map(json.loads, stream))
    return {
        "graph": graph,
        "extract": meta,
        "implementation": implementation(),
        "reasoner": REASONER,
        "registry": registry(),
    }


def prepare(home, graph):
    value = release(home, graph)
    if (home / graph / "validated").read_text().strip() != graph:
        raise ValueError("Unvalidated release")
    key = digest(value)
    state = home / "state"
    if (state / (key + ".revoked")).exists():
        raise ValueError("Revoked release")
    manifest = state / (key + ".json")
    if not manifest.exists():
        manifest.write_text(canonical(value))
    if digest(json.loads(manifest.read_text())) != key:
        raise ValueError("Invalid manifest")
    switch = state / secrets.token_hex(8)
    switch.write_text(
        canonical(
            {
                "id": key,
                "epoch": secrets.token_hex(16),
                "at": datetime.now(timezone.utc).isoformat(),
            }
        )
    )
    switch.replace(state / "candidate")
    return key


def activate(state, key):
    candidate = state / "candidate"
    if (
        json.loads(candidate.read_text())["id"] != key
        or digest(json.loads((state / (key + ".json")).read_text())) != key
        or (state / (key + ".revoked")).exists()
    ):
        raise ValueError("Candidate changed or revoked")
    candidate.replace(state / "current")


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["init", "stage", "invalidate"])
    parser.add_argument("home", type=Path)
    args = parser.parse_args()
    if args.action == "init":
        settings(args.home)
    elif args.action == "stage":
        stage(args.home)
    elif args.action == "invalidate":
        state = args.home / "state"
        (
            state / (json.loads((state / "current").read_text())["id"] + ".revoked")
        ).touch()
