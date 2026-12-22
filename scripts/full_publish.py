"""Publish the independent full book once. The serving graph contains no financial facts."""

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from time import monotonic

from esi.enterprise.schema import PARTIES
from esi.harbor.book_graph import TYPES, projection
from esi.harbor.book_source import KYC, ensure, links_from_index
from esi.harbor.source import HERE, canonical, digest, sha
from scripts.full_release import BOOK, ROOT, Reader
from scripts.portfolio_deploy import docker, populate


def verified():
    receipts = list(ROOT.glob("verified-*.json"))
    ensure(receipts, "No verification receipt")
    audit = json.loads(receipts[0].read_text())
    ensure(
        audit["manifest"] == sha(BOOK / "manifest.json")
        and audit["index"] == sha(BOOK / "resolution.sqlite"),
        "Source seal changed",
    )
    return audit


def export(work):
    seal = verified()
    audit = {}
    with Reader(BOOK).open() as db:
        data = {t: list(db.rows(t, audit)) for t in (*KYC, *PARTIES)}
    links = links_from_index(BOOK, data)
    catalog = projection(data, links, seal["index"])
    (root,) = [
        r["_id"]
        for r in data["parties"]
        if r["legal_name"] == "Meridian Global Holdings"
    ]
    with (work / "rows.jsonl").open("x") as f:
        for kind, t in TYPES.items():
            for r in catalog[t]:
                print(canonical([kind, r]), file=f)
    (work / "projection.json").write_text(
        canonical(
            {
                "native": audit["native"],
                "counts": {t: len(v) for t, v in catalog.items()},
                "root": root,
            }
        )
    )
    return root


def publisher():
    os.umask(0o077)
    start = monotonic()
    work = ROOT / datetime.now(timezone.utc).strftime("graph-%Y%m%dT%H%M%S%f")
    work.mkdir()
    print(work)
    root = export(work)
    files = {
        "rows.jsonl": work / "rows.jsonl",
        **{t + ".ttl": HERE.parent / (t + ".ttl") for t in ["finance", "fibo"]},
        **{t + ".ttl": HERE / (t + ".ttl") for t in ["publish", "portfolio"]},
    }
    manifest = {k: sha(v) for k, v in files.items()}
    manifest.update(
        {p: sha(Path("harbor") / p) for p in ["Harbor.java", "Portfolio.java"]}
    )
    graph = digest(manifest)
    (work / "checksums").write_text("".join(f"{manifest[k]}  {k}\n" for k in files))
    (work / "inputs.json").write_text(canonical(manifest))
    image = "harbor-book-ontology:" + graph
    docker("build", "--target", "ontology", "-f", "harbor/Dockerfile", "-t", image, ".")
    name = "hc-" + graph + "-book"
    stage = "hc-" + graph + "-stage"
    volumes = docker("volume", "ls", "-q", capture=True).splitlines()
    ensure(name not in volumes and stage not in volumes, "Graph collision")
    for vol in [name, stage]:
        docker("volume", "create", vol)
    populate(stage, image, {**files, "checksums": work / "checksums"})
    print("Publishing", graph)
    docker(
        "run",
        "--rm",
        "--network",
        "none",
        "--hostname",
        "localhost",
        "--read-only",
        "--tmpfs",
        "/tmp",
        "-v",
        name + ":/books",
        "-v",
        stage + ":/stage:ro",
        "-e",
        "DIAGNOSTIC_ROOT=" + root,
        "-e",
        "GRAPH_ID=" + graph,
        "-e",
        "BOOK_ID=" + graph,
        "--entrypoint",
        "sh",
        image,
        "-c",
        "cd /stage && sha256sum -c checksums && exec java -Xmx2400m -cp /app/fuseki.jar:/app Portfolio full",
    )
    print("Published", graph)
    seal = verified()
    (work / "ready.json").write_text(
        canonical(
            {
                "graph": graph,
                "manifest": seal["manifest"],
                "index": seal["index"],
                "seconds": monotonic() - start,
            }
        )
    )
    with (ROOT / "published").open("x") as f:
        f.write(work.name)


if __name__ == "__main__":
    publisher()
