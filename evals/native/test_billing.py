"""No network. A large serialized result is not a token count."""

import pytest

from .billing import CONTEXT, micro_usd
from .contract import Halt
from .run import Ledger


def test_long_context_price_boundary():
    assert micro_usd(272000, 2200) == 28300
    assert micro_usd(272001, 2200) == 56050.2
    assert micro_usd(CONTEXT, 2200) == 211650


def test_reservation_preserves_spending_across_interruptions():
    ledger = Ledger(500000, CONTEXT, spent=9660.1)
    ledger.reserve()
    assert ledger.pending == 211650
    ledger.reconcile(400000, 800)
    assert ledger.spent == pytest.approx(90260.1)
    ledger.reserve()
    with pytest.raises(Halt):
        ledger.reserve()
    ledger.reconcile(CONTEXT, 2200)
    with pytest.raises(Halt):
        ledger.reserve()


def test_small_budget_blocks_before_spending():
    ledger = Ledger(150000, CONTEXT)
    with pytest.raises(Halt):
        ledger.reserve()
    assert ledger.pending == ledger.spent == 0
