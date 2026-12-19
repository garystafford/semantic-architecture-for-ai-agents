from itertools import accumulate

import pytest
from rdflib import RDF, Literal, URIRef

from esi.data import AS_OF, START, generate, ledger, project, transactions
from esi.reconcile import check_report, check_snapshot
from esi.semantic import E, SemanticBank, node


def test_ledger_matches_projected_reports():
    scopes = set()
    for group in ledger(30, 18):
        bank = SemanticBank(project(group))
        root = bank.find(group.parties[0].name)[0]["entity_id"]
        report = bank.analyze(root, 30)
        check_report(group, report)
        scopes.add(len(report["entities"]))
    assert scopes == {3, 4}


def test_oracle_detects_wrong_control_assertion():
    group = next(ledger(1))
    data = project(group)
    data["kyc"]["relationships"][-1]["kind"] = "control"
    bank = SemanticBank(data)
    with pytest.raises(ValueError, match="entities mismatch"):
        check_report(
            group, bank.analyze(bank.find(group.parties[0].name)[0]["entity_id"], 30)
        )


def test_snapshot_detects_wrong_amount_and_duplicate():
    data = generate(5, 9)
    rows = data["trading"]["positions"]
    rows.reverse()
    assert check_snapshot(data, 5, 9) == 130
    rows[0]["exposure_usd"] += 1
    with pytest.raises(ValueError, match="Mismatch in trading.positions"):
        check_snapshot(data, 5, 9)
    rows.append(rows[0])
    with pytest.raises(ValueError, match="Duplicate trading.positions"):
        SemanticBank(data)


@pytest.mark.parametrize("count", [0, 1, 50, 1096])
def test_history_closes_to_balance(count):
    balances = generate(2)["core"]["balances"]
    entries = list(transactions(balances, count, 42))
    assert len(entries) == len(balances) * count
    assert entries == list(transactions(balances, count, 42))
    if not count:
        return
    for row in balances:
        account = [t for t in entries if t[0] == row["account_id"]]
        dates = [t[2] for t in account]
        assert dates == sorted(set(dates))
        assert dates[0] >= START and dates[-1] == AS_OF
        amounts = list(accumulate(t[3] for t in account))
        assert min(amounts) >= 0 and max(amounts) == amounts[-1] == row["balance_usd"]


def test_mappings_and_shapes():
    bank = SemanticBank(generate(1))
    bank.validate()
    base = "https://spec.edmcouncil.org/fibo/ontology/"
    for subject, target in [
        (node("entity", "SYN-00000-0"), "BE/LegalEntities/LegalPersons/BusinessEntity"),
        (node("facility", "FAC-0-1"), "FBC/DebtAndEquities/Debt/CreditFacility"),
        (node("collateral", "COL-0-0"), "FBC/DebtAndEquities/Debt/Collateral"),
        (
            node("positions", "POS-0-1"),
            "FBC/ProductsAndServices/FinancialProductsAndServices/Position",
        ),
    ]:
        assert (subject, RDF.type, URIRef(base + target)) in bank.graph
    bank.graph.set((node("facility", "FAC-0-0"), E.drawnUSD, Literal(140_000_001)))
    with pytest.raises(ValueError, match="SHACL validation failed"):
        bank.validate()


def test_missing_asset():
    data = generate(1)
    data["lending"]["collateral"].clear()
    bank = SemanticBank(data)
    with pytest.raises(ValueError, match="Missing collateral"):
        bank.analyze(bank.find("Meridian Global Holdings")[0]["entity_id"])
    with pytest.raises(ValueError, match="SHACL validation failed"):
        bank.validate()
