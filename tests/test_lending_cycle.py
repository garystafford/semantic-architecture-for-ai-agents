from collections import Counter

import pytest

from scripts.lending_cycle import (
    CLOSE,
    PREVIOUS,
    RECORDED,
    booking_rows,
    instructions,
    originations,
)
from scripts.source_event import opening_ledger


def portfolio():
    data = {"lines": [], "accounts": [], "statements": []}
    for n in range(200):
        end = PREVIOUS if n < 60 else "2027-01-01"
        data["lines"].append(
            {
                "facility": f"F{n}",
                "product": "revolver",
                "currency": "USD",
                "borrower_id": f"L{n}",
                "bridge": f"B{n}",
                "spread_bp": 150,
                "committed": 100_000,
                "maturity": end,
                "valid_from": "2025-01-01",
                "valid_until": end,
            }
        )
        data["accounts"].append(
            {
                "account": f"A{n}",
                "product": "servicing",
                "bridge": f"B{n}",
                "cif": f"C{n}",
                "branch": "West",
            }
        )
        data["statements"].append(
            {"account": f"A{n}", "balance": 40_000, "close_day": PREVIOUS}
        )
    return data


def test_renewal_lifecycle_and_issuance():
    data = portfolio()
    loans = list(originations(data, 1616))
    assert loans == list(originations(data, 1616))
    renewals = [r["predecessor"] for r in loans if r["predecessor"]]
    assert 0 < len(renewals) < 60 and len(loans) > len(renewals)
    assert len(set(renewals)) == len(renewals)
    assert all(
        PREVIOUS < r["start"] <= CLOSE < r["end"] and 0 <= r["draw"] <= r["committed"]
        for r in loans
    )
    events = list(instructions(loans))
    assert events[0]["participants"] == events[1]["participants"]
    rows = booking_rows(loans)
    assert (
        len(rows["accounts"])
        == len(rows["obligations"])
        == len(rows["servicing"])
        == len(loans)
    )
    assert len(rows["participations"]) == 3 * len(loans)
    opening = events[0]["values"]
    amounts = opening["initial_draws"]
    records = opening_ledger(opening, RECORDED, set())["records"]
    actual = Counter()
    for item in records:
        r = item["row"]
        if item["table"] == "postings":
            actual[r["account"]] += r["delta"]
        if item["table"] == "statements":
            assert amounts[r["account"]] == actual[r["account"]] == r["balance"]
    with pytest.raises(ValueError, match="new servicing"):
        opening_ledger(opening, RECORDED, set(amounts))
    with pytest.raises(ValueError, match="invalid initial"):
        opening_ledger(
            opening | {"initial_draws": dict.fromkeys(amounts, -1)}, RECORDED, set()
        )
