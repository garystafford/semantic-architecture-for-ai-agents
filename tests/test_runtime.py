"""Offline checks for the permanent R2 launcher and its release boundaries."""

import io
import json
import os
import subprocess
import tarfile

import httpx
import pytest

from esi.harbor.source import sha
from hc16.contract import digest
from scripts import deploy
from scripts.verify_runtime import check_files, verify


@pytest.fixture
def home(tmp_path):
    folder = tmp_path / "bundles" / "r2"
    folder.mkdir(parents=True)
    graph = folder / "graph.nq.gz"
    graph.write_bytes(b"graph fixture")
    releases = {}
    for name, domain in [
        ("h16corp2", "corporate"),
        ("h16diag2", "cases"),
        ("h16people2", "retail"),
    ]:
        index = folder / (name + ".sqlite")
        index.write_bytes(name.encode())
        detail = {"name": name}
        (folder / (name + ".json")).write_text(json.dumps(detail))
        releases[name] = {
            "domain": domain,
            "index": sha(index),
            "manifest": digest(detail),
        }
    manifest = folder / "manifest.json"
    manifest.write_text(
        json.dumps({"bundle": "r2", "graph": sha(graph), "releases": releases})
    )
    (tmp_path / "app.env").write_text(
        f"APP_BUNDLE=r2\nMANIFEST_ID={sha(manifest)}\nGRAPH_VERSION={sha(graph)}\n"
        "HC16_PORT=8096\nCOMPOSE_PROJECT_NAME=harbor\n"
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
        ["sh", "deployment/harbor", "compose", "ps"],
        check=False,
        env={**os.environ, "HC16_HOME": str(tmp_path)},
        capture_output=True,
        text=True,
    )
    assert result.returncode == 1 and "Missing app publication" in result.stderr


def test_staged_files_use_container_ownership(tmp_path):
    secret = tmp_path / "input"
    secret.write_bytes(b"fixture")
    data = deploy.pack([(secret, "graph"), (secret, "reader")])
    with tarfile.open(fileobj=io.BytesIO(data)) as archive:
        assert [(f.name, f.uid, f.gid, f.mode) for f in archive] == [
            ("graph", 1000, 1000, 0o400),
            ("reader", 0, 0, 0o400),
        ]


@pytest.mark.parametrize("failure", ["build", "sha256sum", "up"])
def test_failed_deployment_preserves_previous_env(home, monkeypatch, failure):
    monkeypatch.setenv("HC16_HOME", str(home))
    secrets = home / "secrets"
    secrets.mkdir()
    (secrets / "graph").write_text("fixture")
    for release in ("h16corp2", "h16diag2", "h16people2"):
        for source in ("kyc", "core", "risk", "lending", "trading"):
            (secrets / (release + "_" + source)).write_text("fixture")
    previous = (home / "app.env").read_bytes()

    def docker(args, **kwargs):
        assert args[0] == "docker"
        if failure in args:
            raise subprocess.CalledProcessError(1, args)
        return subprocess.CompletedProcess(args, 0)

    monkeypatch.setattr(subprocess, "run", docker)
    old_mask = os.umask(0o077)
    try:
        with pytest.raises(subprocess.CalledProcessError):
            deploy.deploy("r2")
    finally:
        os.umask(old_mask)
    assert (home / "app.env").read_bytes() == previous


@pytest.mark.parametrize("entry", ["app.env", "releases", "bundles"])
def test_demo_install_protects_existing_bank(tmp_path, entry):
    (tmp_path / entry).touch()
    result = subprocess.run(
        ["sh", "deployment/harbor", "install"],
        check=False,
        env={"HC16_HOME": str(tmp_path), "PATH": "/usr/bin:/bin"},
        capture_output=True,
        text=True,
    )
    assert result.returncode == 1 and "Existing installation" in result.stderr
    assert list(tmp_path.iterdir()) == [tmp_path / entry]


def test_demo_install_rejects_existing_volumes(tmp_path):
    docker = tmp_path / "docker"
    docker.write_text(
        '#!/bin/sh\ntest "$1 $2" = "volume ls" || exit 77\necho "existing-data"\n'
    )
    docker.chmod(0o700)
    result = subprocess.run(
        ["sh", "deployment/harbor", "install"],
        check=False,
        env={"HC16_HOME": str(tmp_path), "PATH": f"{tmp_path}:/usr/bin:/bin"},
        capture_output=True,
        text=True,
    )
    assert (
        result.returncode == 1
        and "Existing enterprise-semantic-intelligence volumes" in result.stderr
    )
