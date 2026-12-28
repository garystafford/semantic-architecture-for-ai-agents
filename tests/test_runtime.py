"""Offline checks for the Harbor Credit 2.0 launcher and its release boundaries."""

import json
import os
import subprocess

import httpx
import pytest

from esi.integrity import sha
from harbor.contract import canonical, digest
from scripts.operational_setup import prepare_secrets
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


@pytest.fixture
def operational_launcher(tmp_path):
    import shutil
    from pathlib import Path

    (tmp_path / "deployment").mkdir()
    for path in ("deployment/operational", ".env.example"):
        shutil.copy(Path(__file__).parents[1] / path, tmp_path / path)
    launcher = tmp_path / "deployment/operational"
    subprocess.run([launcher, "init"], check=True)
    docker = tmp_path / "docker"
    docker.write_text(
        '#!/bin/sh\necho "$*" >> commands\n'
        'if [ "$1 $2" = "volume ls" ]; then echo "$VOLUMES"; fi\n'
    )
    docker.chmod(0o700)

    def launch(command, *args, **settings):
        return subprocess.run(
            [launcher, command, *args],
            env={"PATH": f"{tmp_path}:/usr/bin:/bin", **settings},
            capture_output=True,
            text=True,
        )

    return launch


def test_missing_publication_does_not_start_compose(tmp_path, operational_launcher):
    clock = tmp_path / "output/demo7/heartbeat/clock"
    clock.parent.mkdir(parents=True)
    clock.touch()
    result = operational_launcher("start")
    assert result.returncode == 1 and "Missing operational bank" in result.stderr
    assert not (tmp_path / "commands").exists()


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


def test_only_published_readers_and_no_secret_replacement(keys):
    prepare_secrets(keys, ["h16v5port2"], "current")
    secret = keys / "readers-current.json"
    assert secret.stat().st_mode & 0o077 == 0
    values = json.loads(secret.read_text())
    assert len(values) == 5 and values["h16v5port2_core"] == "test-h16v5port2_core"
    assert all(user.startswith("h16v5port2_") for user in values)
    (keys / "h16v5port2_core").write_text("wrong-installation")
    with pytest.raises(ValueError, match="secret mismatch"):
        prepare_secrets(keys, ["h16v5port2"], "current")
    assert json.loads(secret.read_text()) == values


@pytest.mark.parametrize("bad", ["extra", "linked"])
def test_unsafe_reference_publication_rejected(home, bad):
    bundle = home / "bundles" / "credit2_docker"
    if bad == "extra":
        (bundle / "answer-key.json").write_text("private")
    else:
        index = bundle / "h16v5port2.sqlite"
        index.rename(home / "outside")
        index.symlink_to(home / "outside")
    with pytest.raises(ValueError):
        check_files(home)


@pytest.mark.parametrize("bad", ["reader", "permissions", "linked"])
def test_unsafe_operational_credentials_rejected(keys, bad):
    if bad == "reader":
        (keys / "h16v5port2_risk").unlink()
    elif bad == "permissions":
        (keys / "graph").chmod(0o644)
    else:
        reader = keys / "h16v5port2_core"
        reader.unlink()
        reader.symlink_to(keys / "h16other_core")
    with pytest.raises(ValueError):
        prepare_secrets(keys, ["h16v5port2"], "current")
    assert not list(keys.glob("*.json"))


@pytest.mark.parametrize("failure", ["build", "up", "provision"])
def test_failed_install_preserves_profile(tmp_path, operational_launcher, failure):
    previous = (tmp_path / ".env").read_bytes()
    (tmp_path / "docker").write_text(
        '#!/bin/sh\ncase " $* " in *" $FAILURE "*) exit 42;; esac\n'
    )
    assert operational_launcher("install", FAILURE=failure).returncode == 42
    assert (tmp_path / ".env").read_bytes() == previous


@pytest.mark.parametrize("variable", ["PLATFORM_VOLUME_PROJECT", "DATA_VOLUME_PROJECT"])
def test_install_refuses_reusing_other_projects(tmp_path, operational_launcher, variable):
    assert operational_launcher("install", **{variable: "existing"}).returncode == 1
    assert not (tmp_path / "commands").exists()


@pytest.mark.parametrize(
    "entry", ["heartbeat", "register", "receipts", "bundles", "secrets"]
)
def test_demo_install_protects_existing_bank(tmp_path, operational_launcher, entry):
    home = tmp_path / "output/demo7"
    home.mkdir(parents=True)
    (home / entry).touch()
    result = operational_launcher("install")
    assert result.returncode == 1 and "bank already exists" in result.stderr
    assert list(home.iterdir()) == [home / entry]
    assert not (tmp_path / "commands").exists()


def test_demo_install_rejects_existing_volumes(tmp_path, operational_launcher):
    result = operational_launcher("install", VOLUMES="existing-data")
    assert result.returncode == 1 and "Existing harbor7-data volumes" in result.stderr
    assert "up -d" not in (tmp_path / "commands").read_text()


def test_fresh_install_keeps_provisioning_in_docker(tmp_path, operational_launcher):
    # Stop before the first write to the source databases.
    (tmp_path / "docker").write_text(
        '#!/bin/sh\necho "$*" >> commands\n'
        'case "$*" in *"exec -T kyc"*) exit 42;; esac\n'
    )
    assert operational_launcher("install").returncode == 42
    log = (tmp_path / "commands").read_text()
    assert "com.docker.compose.project=harbor7-platform" in log
    assert "compose -p harbor7-data" in log and "up -d --wait" in log
    assert "harbor7-application" not in log


@pytest.mark.parametrize("fixtures", [False, True])
def test_install_publishes_only_requested_portfolios(tmp_path, operational_launcher, fixtures):
    (tmp_path / "docker").write_text(
        '#!/bin/sh\necho "$*" >> commands\n'
        'case "$*" in\n'
        '  *scripts.load_sources*) : >output/demo7/operator/lending-bootstrap.sql ;;\n'
        '  *scripts.publish_graph*) exit 42 ;;\n'
        'esac\n'
    )
    args = ["--with-test-fixtures"] if fixtures else []
    assert operational_launcher("install", *args).returncode == 42
    log = (tmp_path / "commands").read_text()
    assert ("scripts.operating_example" in log) == fixtures
    assert log.count("scripts.load_sources h16v5port2 corporate 250 1616") == 1
    names = "h16worked h16revolver h16v5port2" if fixtures else "h16v5port2"
    assert log.endswith(f"scripts.publish_graph ops_reporting {names}\n")


def test_lifecycle_checks_cannot_interrupt_the_standard_bank(tmp_path, operational_launcher):
    result = operational_launcher("verify-lifecycle")
    assert result.returncode == 1 and "separate installation" in result.stderr
    assert not (tmp_path / "commands").exists()


def test_install_rejects_a_broken_bank_link(tmp_path, operational_launcher):
    (tmp_path / "output").mkdir()
    (tmp_path / "output/demo7").symlink_to(tmp_path / "missing")
    assert operational_launcher("install").returncode == 1
    assert not (tmp_path / "commands").exists()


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


def test_operational_analyst_key_is_opt_in(tmp_path, operational_launcher):
    commands = tmp_path / "commands"
    profile = tmp_path / ".env"
    assert operational_launcher("analyst").returncode == 0
    command = commands.read_text()
    assert "compose -p harbor7-application -f compose.operational-application.yaml" in command
    assert "--no-deps analyst" in command and "analyst-key.yaml" not in command
    profile.write_text(profile.read_text().replace("PAID_ENABLED=0", "PAID_ENABLED=1"))
    assert operational_launcher("analyst").returncode != 0
    assert commands.read_text() == command
    secret = tmp_path / "key.env"
    secret.write_text("OPENAI_API_KEY=fixture")
    assert operational_launcher("analyst", ESI_OPENAI_ENV_FILE=str(secret)).returncode == 0
    assert "analyst-key.yaml" in commands.read_text()
    assert "fixture" not in commands.read_text()
