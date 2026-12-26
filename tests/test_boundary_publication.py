"""Regression drivers must address only the populations in their own publication."""

import json

import pytest

from scripts import portfolio_ai, portfolio_variants


def publication(tmp_path, releases):
    folder = tmp_path / "bundles" / "credit2_boundary"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "manifest.json").write_text(json.dumps({"releases": releases}))


def test_combined_role_population(tmp_path, monkeypatch):
    monkeypatch.setattr(portfolio_ai, "root", lambda: tmp_path)
    bank = portfolio_ai.BANK
    archived = {"h16v5port": {"domain": "corporate"}}
    publication(tmp_path, archived)
    assert portfolio_ai.corporate_release("live") == bank
    assert portfolio_ai.corporate_release("boundary") == "h16v5port"
    publication(tmp_path, {**archived, bank: {"domain": "corporate"}})
    assert portfolio_ai.corporate_release("boundary") == bank
    publication(tmp_path, {bank: {"domain": "retail"}})
    with pytest.raises(ValueError):
        portfolio_ai.corporate_release("boundary")


def test_directory_rename_preserves_archived_packet(tmp_path, monkeypatch):
    monkeypatch.setattr(portfolio_variants, "root", lambda: tmp_path)
    variant = portfolio_variants.variant
    fresh, data, _ = variant("C2.tie")
    archived = {"h16v5port": {}, "h16bc5d624a8a2": {}}
    publication(tmp_path, archived)
    old, previous, _ = variant("C2.tie", published=True)
    assert old == "h16bc5d624a8a2" and fresh != old
    assert data["ratings"] == previous["ratings"]
    publication(tmp_path, {**archived, fresh: {}})
    assert variant("C2.tie", published=True)[0] == fresh
    publication(tmp_path, {"h16v5port": {}})
    with pytest.raises(ValueError):
        variant("C2.tie", published=True)
