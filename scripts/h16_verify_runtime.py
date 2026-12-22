"""Verify an existing R2 publication against the local API and Fuseki viewer."""

import json
import os
from pathlib import Path

import httpx

from esi.harbor.source import sha
from hc16.contract import digest, require


def check_files(home):
    config = dict(
        line.split("=", 1)
        for line in (home / "r2.env").read_text().splitlines()
        if line
    )
    bundle = home / "bundles" / "r2"
    manifest = bundle / "manifest.json"
    require(sha(manifest) == config["MANIFEST_ID"], "R2 manifest mismatch")
    meta = json.loads(manifest.read_text())
    require(
        config["COMPOSE_PROJECT_NAME"] == "harbor-v16"
        and config["HC16_PORT"] == "8096"
        and meta["bundle"] == "r2"
        and meta["graph"] == config["GRAPH_VERSION"] == sha(bundle / "graph.nq.gz"),
        "R2 graph or project mismatch",
    )
    require(
        set(meta["releases"]) == {"h16corp2", "h16diag2", "h16people2"},
        "Unexpected R2 populations",
    )
    for name, release in meta["releases"].items():
        description = json.loads((bundle / (name + ".json")).read_text())
        require(
            digest(description) == release["manifest"]
            and sha(bundle / (name + ".sqlite")) == release["index"],
            "R2 population mismatch",
        )
    return config


def verify(config, client):
    ready = client.get("http://127.0.0.1:8096/ready").raise_for_status().json()
    require(
        ready.get("ready") is True and ready["manifest"] == config["MANIFEST_ID"],
        "Service release mismatch",
    )
    viewer = "http://127.0.0.1:10444"
    client.get(viewer + "/health").raise_for_status()
    catalog = client.get(viewer + "/graphs").raise_for_status().json()
    require(
        catalog["release"] == config["GRAPH_VERSION"]
        and "urn:hc16:ontology" in catalog["graphs"],
        "Explorer release mismatch",
    )
    return len(catalog["graphs"])


if __name__ == "__main__":
    config = check_files(Path(os.environ["HC16_HOME"]))
    with httpx.Client(trust_env=False, timeout=20) as client:
        count = verify(config, client)
    print(f"R2 publication, API and Fuseki viewer match ({count} named graphs).")
