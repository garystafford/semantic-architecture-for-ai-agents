"""Offline checks for the continuation ledger and optional private trace validation."""

import pytest

from esi.agent import LoopError
from scripts.phase8 import RESERVE
from scripts.phase8_checks import ROOT
from scripts.phase8_live_receipt import aggregate_chain
from scripts.phase8_reconcile import analyst_checks, evidence, ledger_totals, prior_case


def test_charge_and_unsettled_reservation():
    reservation = {
        "case": "case",
        "request": 1,
        "prior": RESERVE,
        "reservation": RESERVE,
    }
    settled = {
        "case": "case",
        "request": 1,
        "input": 1000,
        "cached": 500,
        "output": 100,
        "cumulative_upper": RESERVE + 150000,
        "estimated_nanodollars": 105000,
    }
    assert ledger_totals([reservation, settled], RESERVE) == (RESERVE + 150000, 105000)
    for rows in [
        [reservation],
        [reservation, dict(settled, cached=750)],
        [dict(reservation, prior=0), settled],
        [reservation, dict(settled, request=2)],
    ]:
        with pytest.raises(LoopError):
            ledger_totals(rows, RESERVE)


TRACE = ROOT / "preflight-2" / "analyst-REST"


@pytest.mark.skipif(not TRACE.exists(), reason="requires local analyst preflight trace")
@pytest.mark.parametrize(
    "mutation",
    [
        "repeat",
        "scope",
        "release",
        "query",
        "output",
        "history",
        "control",
        "authorization",
    ],
)
def test_private_lookup_recovery(mutation):
    receipt, reservation, upper, cost, count = prior_case(ROOT)
    assert receipt["lookup_hits"] == [0, 1]
    assert (reservation, upper, cost, count) == (RESERVE, 29454000, 853040, 5)
    audit, host, model = evidence(TRACE)
    if mutation == "repeat":
        audit[1]["query"] = audit[2]["query"]
    if mutation == "scope":
        audit[1]["interaction"] = "other"
    if mutation == "release":
        audit[1]["release"] = "other"
    if mutation == "query":
        audit[1]["transport"] = "MCP"
    if mutation == "output":
        audit[1]["output"] = audit[2]["output"]
    if mutation == "history":
        model[2]["request"]["input"][-1]["output"] = "[1]"
    if mutation == "control":
        audit[1]["native"][0]["rows"] = []
    if mutation == "authorization":
        audit[1]["outcome"] = "denied"
    with pytest.raises(LoopError):
        analyst_checks(TRACE, "REST", audit, host, model)


@pytest.mark.parametrize("transport", ["REST", "MCP"])
def test_aggregate_private_and_redacted_ids(transport):
    folder = ROOT / "finish-2" / ("aggregate-" + transport)
    if not (folder / "verified.json").exists():
        pytest.skip("requires local aggregate preflight trace")
    audit, host, model = evidence(folder)
    assert aggregate_chain(folder, transport, audit, host, model)["contributions"] == 42
    call = next(v for v in host if v["type"] == "call")
    call["arguments"] = {"query": "private data"}
    with pytest.raises(LoopError, match="disclosure"):
        aggregate_chain(folder, transport, audit, host, model)
    call["arguments"] = {}
    model[1]["calls"][0]["call_id"] = "different"
    with pytest.raises((LoopError, ValueError)):
        aggregate_chain(folder, transport, audit, host, model)
