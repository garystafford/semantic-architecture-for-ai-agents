import pytest
from rdflib import RDF, URIRef

from esi.data import generate
from esi.semantic import E, SemanticBank


def test_reproducible():
    assert generate(3, 7) == generate(3, 7)
    assert generate(3, 7) != generate(3, 8)


def test_meridian_gold():
    bank = SemanticBank(generate(2))
    root = bank.find("Meridian Global Holdings")[0]["entity_id"]
    result = bank.analyze(root, 30)
    assert result["entities"] == [
        "Meridian Components",
        "Meridian Global Holdings",
        "Meridian Logistics",
    ]
    assert result["exposure_usd"] == {
        "drawn": 184200000,
        "undrawn": 72600000,
        "derivatives": 38400000,
        "guarantees": 26800000,
        "gross_commitment_exposure": 322000000,
    }
    assert result["limit_breach_usd"] == 72000000
    assert result["unique_collateral_usd"] == 100000000
    assert result["stressed_collateral_usd"] == 70000000
    assert result["shared_collateral_within_group"] == {
        "COL-0-0": ["FAC-0-0", "FAC-0-1"]
    }
    assert {e["source"] for e in result["evidence"]} == {
        "kyc",
        "core",
        "lending",
        "trading",
        "risk",
    }
    assert (URIRef(root), RDF.type, E.LegalEntity) in bank.graph
    child = URIRef(bank.find("Meridian Components")[0]["entity_id"])
    minority = URIRef(bank.find("Meridian Ventures")[0]["entity_id"])
    assert (URIRef(root), E.controls, child) in bank.graph
    assert (URIRef(root), E.controlsDirectly, child) not in bank.graph
    assert (URIRef(root), E.controls, minority) not in bank.graph


def test_missing_balance_fails_closed():
    data = generate(1)
    data["core"]["balances"].pop(0)
    bank = SemanticBank(data)
    with pytest.raises(ValueError, match="Missing core balance"):
        bank.analyze(bank.find("Meridian Global Holdings")[0]["entity_id"])


def test_unresolved_identity_fails_closed():
    data = generate(1)
    data["trading"]["positions"][0]["registration_number"] = "UNKNOWN"
    with pytest.raises(ValueError, match="Unresolved registration"):
        SemanticBank(data)


def test_invalid_haircut():
    bank = SemanticBank(generate(1))
    with pytest.raises(ValueError):
        bank.analyze(bank.find("Meridian Global Holdings")[0]["entity_id"], 101)
