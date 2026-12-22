"""Offline safeguards for the unscored run. No provider or service calls."""

import json
from types import SimpleNamespace as Record

import pytest

from demo.harbor_agent import PORTFOLIO, portfolio_result, portfolio_turn
from esi.agent import LoopError
from esi.harbor.portfolio import SEGMENT
from esi.harbor.source import DAY
from scripts.phase8 import CAP, RESERVE, Budget, Meter, expose
from scripts.phase8_checks import RELEASE, validate_group

ARGS = {"as_of": DAY, "segment": SEGMENT}


def book():
    return {
        "release": RELEASE,
        "evidence_ref": "a" * 32,
        "as_of": DAY,
        "snapshot": "hc_full1",
        "status": "incomplete",
        "missing_amounts": {},
        "share_pct": None,
        "eligible_usd": None,
        "book_usd": 60,
        "known_usd": {"eligible": 10, "ineligible": 30, "unknown": 20},
        "root_counts": {"eligible": 1, "ineligible": 2, "unknown": 1},
        "known_components_usd": {
            "drawn": 20,
            "undrawn": 10,
            "derivatives": 20,
            "guarantees": 10,
        },
        "coverage": {
            "unallocated_usd": {
                "unclassified_root": 7,
                "unconfirmed_identity_or_ancestry": 13,
            }
        },
        "private": "hidden",
    }


def test_cost_reserve_and_unknown_usage(tmp_path):
    b = Budget(tmp_path / "events")
    b.reserve("one")
    with pytest.raises(LoopError):
        b.reserve("two")
    b.settle(
        "one",
        Record(
            input_tokens=1000,
            output_tokens=200,
            input_tokens_details=Record(cached_tokens=500),
        ),
    )
    assert b.estimate == 155000 and b.ceiling_used == 200000
    b.ceiling_used = CAP - RESERVE + 1
    with pytest.raises(LoopError):
        b.reserve("two")
    b.ceiling_used = 0
    b.reserve("two")
    with pytest.raises(LoopError):
        b.settle("two", Record(input_tokens=1, output_tokens=2300))
    assert b.pending


def test_no_hidden_reasoning():
    assert expose(Record(type="reasoning", encrypted_content="private")) == {
        "type": "reasoning"
    }


@pytest.mark.parametrize(
    "mutation",
    [
        {"release": "other"},
        {"status": "complete"},
        {"eligible_usd": 10},
        {"book_usd": 40},
        {"share_pct": 20},
        {"evidence_ref": ""},
    ],
)
def test_unverified_portfolio(mutation):
    with pytest.raises(LoopError):
        portfolio_result(None, lambda n, a: book() | mutation, ARGS, RELEASE)


def test_model_must_call_tool_and_cannot_replace_verified_answer():
    events = []
    call = Record(
        type="function_call",
        name="analyze_portfolio",
        arguments=json.dumps(ARGS),
        call_id="test",
    )

    def create(**kwargs):
        assert kwargs["tools"] == [PORTFOLIO]
        if len(kwargs["input"]) == 1:
            return Record(status="completed", output=[call], output_text="")
        assert "hidden" not in kwargs["input"][-1]["output"]
        return Record(status="completed", output=[], output_text="Invented share 80%")

    out = portfolio_turn(
        None,
        lambda n, a: book(),
        "Question",
        "gpt-6-luna",
        Record(responses=Record(create=create)),
        events.append,
        RELEASE,
    )
    assert "%" not in out and "withheld" in out and "$60 USD" in out
    assert [r["type"] for r in events] == [
        "request",
        "call",
        "result",
        "request",
        "answer",
    ]
    client = Record(
        responses=Record(
            create=lambda **kw: Record(
                status="completed", output=[], output_text="uncorroborated"
            )
        )
    )
    with pytest.raises(LoopError):
        portfolio_turn(
            None, None, "Question", "gpt-6-luna", client, events.append, RELEASE
        )


def test_no_aggregate_leak_before_spend(tmp_path):
    b = Budget(tmp_path / "events")
    m = Meter(Record(max_retries=0), b, tmp_path, "aggregate")
    with pytest.raises(LoopError, match="Private detail"):
        m.create(
            model="gpt-6-luna",
            max_output_tokens=2200,
            store=False,
            parallel_tool_calls=False,
            reasoning={"effort": "low"},
            tools=[{"name": "find_entities"}, {"name": "analyze_exposure"}],
            input=[{"role": "user", "content": "Meridian"}],
        )
    assert b.count == 0


def test_missing_provenance():
    with pytest.raises(LoopError):
        validate_group({"native": []})
