"""Offline checks for regression coverage and isolated Docker publications."""

import csv
import json
from pathlib import Path

import pytest

from scripts.credit_controls import validation_networks
from scripts.operation_rejections import delivery_cases


def test_delivery_matrix_includes_every_recorded_fault():
    with Path("docs/regression-results.csv").open(newline="") as stream:
        expected = {
            row["Scenario"]
            for row in csv.DictReader(stream)
            if row["Test data"] == "Damaged copy of bank records"
        }
    cases = delivery_cases()
    assert len(cases) == len(expected) == 21
    assert set(cases) == expected


def test_docker_checks_mount_the_analyst_configuration_read_only():
    config = "deployment/credit2-models.json"
    compose = Path("compose.operational-tools.yaml").read_text()
    assert Path(config).is_file()
    assert f"./{config}:/app/{config}:ro" in compose.split("  checks:", 1)[1]


def test_networks_are_distinct_for_rollover_and_leave_bank_external():
    networks = [validation_networks("10.42.7.0/24", n) for n in (0, 1)]
    assert all(set(item) == {"private", "analyst", "local"} for item in networks)
    blocks = {
        spec["ipam"]["config"][0]["subnet"]
        for item in networks
        for spec in item.values()
    }
    assert len(blocks) == 6


@pytest.mark.parametrize(
    ("pool", "index"),
    [("8.8.8.0/24", 0), ("10.10.0.0/16", 0), ("10.42.7.0/24", 5)],
)
def test_invalid_test_network(pool, index):
    with pytest.raises(ValueError):
        validation_networks(pool, index)


def test_rollover_rejects_a_missing_credit_binding(tmp_path, monkeypatch):
    from scripts import portfolio_cohorts
    from scripts.credit_bank import BANK

    scopes = tmp_path / "bundles" / "credit2_scopes"
    scopes.mkdir(parents=True)
    manifest = {"releases": {BANK: {"domain": "corporate"}}}
    path = scopes / "manifest.json"
    path.write_text(json.dumps(manifest))
    monkeypatch.setattr(
        portfolio_cohorts, "cohorts", lambda: ([], [], {"five": 5, "six": 6})
    )
    cases = ("U1.scoped", "U2.five", "U2.six", "U2.rollover", "U4.rollover")
    questions = {case: {"release": BANK} for case in cases}
    expected = {case: {"values": {}} for case in cases}
    with pytest.raises(ValueError, match="Republish credit2_scopes"):
        portfolio_cohorts.privacy(tmp_path, questions, expected, {})
    manifest["credit_releases"] = [BANK]
    path.write_text(json.dumps(manifest))
    portfolio_cohorts.privacy(tmp_path, questions, expected, {})
    assert questions["U1.scoped"]["release"] == BANK
    assert questions["U4.rollover"]["release"] == BANK
    assert questions["U2.rollover"]["release"] == "h16psmall"


def test_publisher_retains_only_compatible_credit_bindings(tmp_path, monkeypatch):
    from esi.integrity import sha
    from scripts.credit_bank import BANK
    from scripts.publish_graph import publish
    from scripts.verify_runtime import check_bundle

    monkeypatch.setenv("HC16_HOME", str(tmp_path))
    monkeypatch.delenv("HARBOR_OPERATIONAL", raising=False)
    (tmp_path / "secrets").mkdir()
    bundles = tmp_path / "bundles"
    base = bundles / "credit2_original"
    publish(base.name, [])
    original = check_bundle(base)
    inventory, index = base / (BANK + ".json"), base / (BANK + ".sqlite")
    inventory.write_text("{}")
    index.touch()
    original["credit_releases"] = [BANK]
    original["releases"][BANK] = {"manifest": sha(inventory), "index": sha(index)}
    manifest = base / "manifest.json"
    manifest.write_text(json.dumps(original))
    publish("credit2_copy", [], base)
    copy = check_bundle(bundles / "credit2_copy")
    assert copy["credit_releases"] == [BANK]
    assert copy["releases"] == original["releases"]
    original["cover_version"] = "stale"
    manifest.write_text(json.dumps(original))
    with pytest.raises(ValueError, match="incompatible credit baseline"):
        publish("credit2_invalid", [], base)
