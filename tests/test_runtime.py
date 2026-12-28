"""Offline checks for the Harbor Credit 2.0 launcher and its release boundaries."""

import json
import os
import subprocess

import httpx
import pytest

from esi.integrity import sha
from harbor.contract import canonical, digest
from scripts import deploy
from scripts.verify_runtime import check_files, verify


@pytest.fixture
def home(tmp_path):
    folder = tmp_path / "bundles" / "credit2_docker"
    folder.mkdir(parents=True)
    graph = folder / "graph.nq.gz"
    graph.write_bytes(b"graph fixture")
    releases = {}
    for name, domain in [
        ("h16v5port2", "corporate"),
        ("h16diag2", "cases"),
        ("h16worked", "corporate"),
    ]:
        index = folder / (name + ".sqlite")
        index.write_bytes(name.encode())
        detail = {"name": name}
        (folder / (name + ".json")).write_text(canonical(detail))
        releases[name] = {
            "domain": domain,
            "index": sha(index),
            "manifest": digest(detail),
        }
    manifest = folder / "manifest.json"
    manifest.write_text(
        json.dumps(
            {
                "bundle": "credit2_docker",
                "graph": sha(graph),
                "releases": releases,
                "credit_releases": ["h16v5port2"],
            }
        )
    )
    (tmp_path / "credit2.env").write_text(
        f"APP_BUNDLE=credit2_docker\nMANIFEST_ID={sha(manifest)}\nGRAPH_VERSION={sha(graph)}\n"
        "HC16_PORT=8098\nEXPLORER_PORT=10445\nCOMPOSE_PROJECT_NAME=harbor-credit2\n"
    )
    return tmp_path


@pytest.mark.parametrize(
    "filename", ["manifest.json", "graph.nq.gz", "h16worked.sqlite", "h16v5port2.json"]
)
def test_wrong_publication(home, filename):
    (home / "bundles" / "credit2_docker" / filename).write_bytes(b"{}")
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
                    "manifest": (
                        "other" if mismatch == "manifest" else config["MANIFEST_ID"]
                    ),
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


@pytest.fixture
def keys(home, monkeypatch):
    monkeypatch.setenv("HC16_HOME", str(home))
    folder = home / "secrets"
    folder.mkdir()
    previous = os.umask(0o077)
    try:
        (folder / "graph").write_text("test-graph-secret")
        for release in ("h16v5port2", "h16diag2", "h16worked", "h16other"):
            for source in ("kyc", "core", "risk", "lending", "trading"):
                name = release + "_" + source
                (folder / name).write_text("test-" + name)
        yield folder
    finally:
        os.umask(previous)


def test_only_published_readers_and_no_staging_volumes(home, keys, monkeypatch):
    commands = []

    def docker(*args, env):
        assert args[:5] == (
            "compose",
            "-p",
            "harbor-credit2",
            "-f",
            "compose.knowledge-platform.yaml",
        )
        assert env["HC16_HOME"] == str(home.resolve())
        assert env["EXPLORER_UID"] == str((keys / "graph").stat().st_uid)
        commands.append(args)

    monkeypatch.setattr(deploy, "run", docker)
    deploy.deploy("credit2_docker")
    config = check_files(home)
    assert [args[5] for args in commands] == ["config", "build", "up"]
    secret = keys / ("readers-" + config["MANIFEST_ID"] + ".json")
    assert secret.stat().st_mode & 0o077 == 0
    values = json.loads(secret.read_text())
    assert len(values) == 15 and values["h16v5port2_core"] == "test-h16v5port2_core"
    assert not any(user.startswith("h16other") for user in values)
    assert "test-" not in (home / "credit2.env").read_text()
    commands.clear()
    deploy.deploy("credit2_docker", no_build=True, prepare_only=True)
    assert [args[5] for args in commands] == ["config"]
    (keys / "h16v5port2_core").write_text("wrong-installation")
    with pytest.raises(ValueError, match="secret mismatch"):
        deploy.deploy("credit2_docker")
    assert json.loads(secret.read_text()) == values


@pytest.mark.parametrize("bad", ["extra", "linked", "reader", "permissions"])
def test_unsafe_publication_rejected_before_docker(home, keys, monkeypatch, bad):
    bundle = home / "bundles" / "credit2_docker"
    if bad == "extra":
        (bundle / "answer-key.json").write_text("private")
    elif bad == "linked":
        index = bundle / "h16v5port2.sqlite"
        index.rename(home / "outside")
        index.symlink_to(home / "outside")
    elif bad == "reader":
        (keys / "h16worked_risk").unlink()
    else:
        (keys / "graph").chmod(0o644)
    monkeypatch.setattr(deploy, "run", lambda *a, **k: pytest.fail("Docker called"))
    with pytest.raises(ValueError):
        deploy.deploy("credit2_docker")


def test_graph_only_does_not_prepare_reader_credentials(home, keys, monkeypatch):
    monkeypatch.setattr(deploy, "run", lambda *a, **k: None)
    deploy.deploy("credit2_docker", only=True, prepare_only=True)
    assert (home / "credit2_docker.graph.env").exists()
    assert not list(keys.glob("*.json"))


@pytest.mark.parametrize("failure", ["config", "build", "up"])
def test_failed_deployment_preserves_previous_env(home, keys, monkeypatch, failure):
    previous = (home / "credit2.env").read_bytes()

    def docker(args, **kwargs):
        assert args[0] == "docker"
        if failure in args:
            raise subprocess.CalledProcessError(1, args)
        return subprocess.CompletedProcess(args, 0)

    monkeypatch.setattr(subprocess, "run", docker)
    with pytest.raises(subprocess.CalledProcessError):
        deploy.deploy("credit2_docker")
    assert (home / "credit2.env").read_bytes() == previous


def test_validation_keeps_migrated_platform_volumes_isolated(home, keys, monkeypatch):
    monkeypatch.setenv("PLATFORM_VOLUME_PROJECT", "existing")
    monkeypatch.setenv("PLATFORM_VOLUMES_EXTERNAL", "true")
    manifest = home / "bundles" / "credit2_docker" / "manifest.json"
    data = json.loads(manifest.read_text())
    data["releases"] = {"h16diag2": data["releases"]["h16diag2"]}
    for name in ("h16v5port2", "h16worked"):
        for suffix in (".json", ".sqlite"):
            (manifest.parent / (name + suffix)).unlink()
    manifest.write_text(canonical(data))
    previous = (home / "credit2.env").read_bytes()
    commands = []

    def docker(*args, env):
        assert args[2] == env["PLATFORM_VOLUME_PROJECT"] == "harbor-validation"
        assert env["PLATFORM_VOLUMES_EXTERNAL"] == "false"
        commands.append(args)

    monkeypatch.setattr(deploy, "run", docker)
    deploy.deploy("credit2_docker", validation=True, no_build=True)
    assert commands[-1][-2:] == ("ontology", "semantic")
    assert (home / "credit2.env").read_bytes() == previous


@pytest.mark.parametrize(
    "entry", ["credit2.env", "app.env", "releases", "bundles", "secrets"]
)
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
    assert result.returncode == 1 and "Existing data-sources volumes" in result.stderr


def test_fresh_install_loads_and_publishes_both_credit_examples(tmp_path, monkeypatch):
    from scripts import install_credit
    from scripts.credit_example import records

    monkeypatch.setenv("HC16_HOME", str(tmp_path))
    calls = []
    monkeypatch.setattr(
        install_credit, "load", lambda *a, **kw: calls.append(("load", a, kw))
    )
    monkeypatch.setattr(
        install_credit, "publish", lambda *a, **kw: calls.append(("publish", a, kw))
    )
    install_credit.install()
    assert calls == [
        ("load", ("h16v5port2", "corporate", 250, 1616), {}),
        ("load", ("h16worked", "corporate", 2, 1616), {"producer": records}),
        ("publish", ("credit2_docker", ["h16v5port2", "h16worked"]), {}),
    ]


def test_install_cannot_reload_a_published_bank(home, monkeypatch):
    from scripts import install_credit

    monkeypatch.setenv("HC16_HOME", str(home))
    monkeypatch.setattr(install_credit, "load", lambda *a: pytest.fail("source write"))
    with pytest.raises(ValueError, match="Existing installation"):
        install_credit.install()


def test_runtime_requires_the_correct_portfolio(home):
    bundle = home / "bundles" / "credit2_docker"
    manifest = bundle / "manifest.json"
    config = home / "credit2.env"
    old = sha(manifest)
    data = json.loads(manifest.read_text())
    data["credit_releases"] = ["h16worked"]
    manifest.write_text(canonical(data))
    config.write_text(config.read_text().replace(old, sha(manifest)))
    with pytest.raises(ValueError, match="credit populations"):
        check_files(home)
