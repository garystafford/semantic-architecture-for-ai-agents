"""Verify the selected publication against the local API and Fuseki viewer."""

import json
import os
import re
from pathlib import Path

import httpx

from esi.integrity import sha
from harbor.contract import require
from harbor.native import check_name


def check_bundle(bundle):
    """Only published files may be visible through the read-only directory mount."""
    require(not bundle.is_symlink(), "Unexpected bundle link")
    manifest = bundle / "manifest.json"
    require(manifest.is_file() and not manifest.is_symlink(), "Missing manifest")
    meta = json.loads(manifest.read_text())
    require(meta["bundle"] == bundle.name, "Publication name mismatch")
    expected = {"manifest.json", "graph.nq.gz"}
    for name in meta["releases"]:
        check_name(name)
        expected.update((name + ".json", name + ".sqlite"))
    require(
        {p.name for p in bundle.iterdir()} == expected
        and all(
            (bundle / f).is_file() and not (bundle / f).is_symlink() for f in expected
        ),
        "Unexpected, linked or missing publication files",
    )
    require(sha(bundle / "graph.nq.gz") == meta["graph"], "Publication graph mismatch")
    for name, release in meta["releases"].items():
        require(
            sha(bundle / (name + ".json")) == release["manifest"]
            and sha(bundle / (name + ".sqlite")) == release["index"],
            "Publication population mismatch",
        )
    return meta


def check_files(home):
    config = dict(
        line.split("=", 1)
        for line in (home / "credit2.env").read_text().splitlines()
        if line
    )
    selected = config["APP_BUNDLE"]
    require(re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]*", selected), "Invalid bundle")
    bundle = home / "bundles" / selected
    manifest = bundle / "manifest.json"
    require(sha(manifest) == config["MANIFEST_ID"], "Publication manifest mismatch")
    meta = check_bundle(bundle)
    require(
        config["COMPOSE_PROJECT_NAME"] == "harbor-credit2"
        and config["HC16_PORT"] == "8098"
        and config["EXPLORER_PORT"] == "10445"
        and meta["graph"] == config["GRAPH_VERSION"],
        "Publication graph or project mismatch",
    )
    require(
        selected.startswith("credit2_")
        and "h16v5port2" in meta.get("credit_releases", [])
        and meta["releases"].get("h16worked", {}).get("domain") == "corporate"
        and all(
            meta["releases"].get(name, {}).get("domain") == "corporate"
            for name in meta["credit_releases"]
        ),
        "Missing or invalid credit populations",
    )
    return config


def verify(config, client):
    ready = client.get("http://127.0.0.1:8098/ready").raise_for_status().json()
    require(
        ready.get("ready") is True and ready["manifest"] == config["MANIFEST_ID"],
        "Service release mismatch",
    )
    viewer = "http://127.0.0.1:10445"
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
    print(f"Selected publication, API and Fuseki viewer match ({count} named graphs).")
