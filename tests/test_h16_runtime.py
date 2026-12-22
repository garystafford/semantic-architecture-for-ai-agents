"""Offline checks for the permanent R2 launcher and its release boundaries."""

import json
import os
import subprocess

import httpx
import pytest

from esi.harbor.source import sha
from hc16.contract import digest
from scripts.h16_verify_runtime import check_files, verify


@pytest.fixture
def home(tmp_path):
    folder = tmp_path / "bundles" / "r2"
    folder.mkdir(parents=True)
    graph = folder / "graph.nq.gz"
    graph.write_bytes(b"graph fixture")
    releases = {}
    for name in ("h16corp2", "h16people2", "h16diag2"):
        index = folder / (name + ".sqlite")
        index.write_bytes(name.encode())
        detail = {"name": name}
        (folder / (name + ".json")).write_text(json.dumps(detail))
        releases[name] = {"index": sha(index), "manifest": digest(detail)}
    manifest = folder / "manifest.json"
    manifest.write_text(
        json.dumps({"bundle": "r2", "graph": sha(graph), "releases": releases})
    )
    (tmp_path / "r2.env").write_text(
        f"MANIFEST_ID={sha(manifest)}\nGRAPH_VERSION={sha(graph)}\n"
        "HC16_PORT=8096\nCOMPOSE_PROJECT_NAME=harbor-v16\n"
    )
    return tmp_path


@pytest.mark.parametrize(
    "filename", ["manifest.json", "graph.nq.gz", "h16people2.sqlite", "h16corp2.json"]
)
def test_wrong_publication(home, filename):
    (home / "bundles" / "r2" / filename).write_bytes(b"{}")
    with pytest.raises(ValueError, match="mismatch"):
        check_files(home)


@pytest.mark.parametrize("mismatch", [None, "manifest", "graph"])
def test_runtime_binding(home, mismatch):
    config = check_files(home)

    def respond(request):
        if request.url.path == "/ready":
            return httpx.Response(
                200,
                json={
                    "ready": True,
                    "manifest": "other"
                    if mismatch == "manifest"
                    else config["MANIFEST_ID"],
                },
            )
        if request.url.path == "/health":
            return httpx.Response(200, text="ready")
        assert request.url.path == "/graphs"
        return httpx.Response(
            200,
            json={
                "graphs": ["urn:hc16:ontology"],
                "release": "other" if mismatch == "graph" else config["GRAPH_VERSION"],
            },
        )

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        if mismatch:
            with pytest.raises(ValueError, match="mismatch"):
                verify(config, client)
        else:
            assert verify(config, client) == 1


def test_missing_publication_does_not_start_compose(tmp_path):
    result = subprocess.run(
        ["sh", "deployment16/harbor", "compose", "ps"],
        check=False,
        env={**os.environ, "HC16_HOME": str(tmp_path)},
        capture_output=True,
        text=True,
    )
    assert result.returncode == 1 and "Missing R2 publication" in result.stderr
