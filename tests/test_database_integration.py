"""Opt-in: start Compose and seed the demo before running."""

import os

import pytest

from esi.semantic import SemanticBank


@pytest.mark.skipif(
    os.getenv("ESI_TEST_DATABASES") != "1",
    reason="requires five seeded Docker services",
)
def test_five_database_meridian():
    from esi.storage import load

    bank = SemanticBank(load("Meridian Global Holdings"))
    result = bank.analyze(bank.find("Meridian Global Holdings")[0]["entity_id"], 30)
    assert result["exposure_usd"]["gross_commitment_exposure"] == 322_000_000
    assert result["limit_breach_usd"] == 72_000_000
    assert result["stressed_collateral_usd"] == 70_000_000
    assert {e["source"] for e in result["evidence"]} == {
        "kyc",
        "core",
        "lending",
        "trading",
        "risk",
    }


@pytest.mark.skipif(
    os.getenv("ESI_TEST_DATABASES") != "1",
    reason="requires five seeded Docker services",
)
def test_database_tool_parity():
    from esi.data import generate
    from esi.storage import DatabaseBank

    fixture = SemanticBank(generate(1))
    live = DatabaseBank()
    assert live.find("meridian") == fixture.find("meridian")
    for match in live.find("meridian"):
        key = match["entity_id"]
        assert live.analyze(key, 30) == fixture.analyze(key, 30)
