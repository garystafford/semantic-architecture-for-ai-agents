"""Post-diagnostic regression checks. No provider calls or historical grade changes."""

import pytest
from tests.test_harbor_contrasts import project
from tests.test_harbor_repairs import plan

from demo.analyst import check_meaning
from harbor.planner import Evaluation


@pytest.mark.parametrize(
    "condition",
    [
        ["any", "s.sureties", "g", True],
        ["eq", "$s.country", "GB"],
        ["not", ["missing", "$s.root"]],
        "$s.standalone",
        False,
        ["and", True, True],
    ],
)
def test_count_predicate_goes_in_filter_only(condition):
    with pytest.raises(ValueError, match="qualifying rows"):
        plan(select={"n": ["count", "children", "s", condition]})
    plan(select={"n": ["count", "children", "s", True, condition]})


def test_count_does_not_duplicate_one_unknown_obligor():
    w = project("I3", "same_variable")
    root = w.byid["groups", "P"]
    filtered = ["count", "children", "s", True, ["any", "s.sureties", "g", True]]
    actual = ["ge", filtered, 2]
    plan(select={"two": actual})
    e = Evaluation(w)
    assert e.value(["count", "children", "s", True], root) >= 2
    assert e.value(filtered, root) == 1
    assert e.value(actual, root) is False
    plan(measures={"n": ["count"]})
    with pytest.raises(ValueError, match="row count"):
        plan(measures={"n": ["count", "predicate"]})


def test_gross_and_product_populations():
    q = "List active servicing accounts"
    with pytest.raises(ValueError, match="servicing"):
        check_meaning(q, plan("accounts"))
    check_meaning(q, plan("accounts", where=["eq", "$product", "servicing"]))
    q = "Show each trade and its closing gross exposure, including missing marks"
    with pytest.raises(ValueError, match="all trades"):
        check_meaning(q, plan("marks", select={"gross": "$usd"}))
    check_meaning(q, plan("trades", select={"gross": "$gross_usd"}))


@pytest.mark.parametrize(
    "expr",
    [
        ["le", "$booked", "2025-12-31"],
        ["ge", "2025-12-31", "$booked"],
        ["eq", "$booked", "2025-12-31"],
        ["in", "$booked", "2025-12-31"],
    ],
)
def test_utc_boundary(expr):
    with pytest.raises(ValueError, match="UTC timestamp"):
        plan("postings", where=expr)
    plan(
        "postings",
        where=["and", ["ge", "$booked", "2025-12-01"], ["lt", "$booked", "2026-01-01"]],
    )
    plan("postings", where=["le", "$value_day", "2025-12-31"])
    plan("postings", where=["le", "$booked", "2025-12-31T12:00:00Z"])


def test_restated_trade_exposure_keeps_the_trade_population():
    q = "Show closing gross USD exposure by trade restated using information known January 31, 2026."
    with pytest.raises(ValueError, match="all trades"):
        check_meaning(
            q,
            plan(
                "marks", select={"id": "$trade", "gross": "$usd"}, known_at="2026-01-31"
            ),
        )
    check_meaning(
        q,
        plan(
            "trades",
            select={"id": "$trade", "gross": "$gross_usd"},
            known_at="2026-01-31",
        ),
    )


@pytest.mark.parametrize(
    "q",
    [
        "Show deposit and servicing accounts",
        "List accounts that are not servicing accounts",
        "List all active accounts, flag which are servicing accounts.",
    ],
)
def test_mixed_populations_are_legitimate(q):
    check_meaning(q, plan("accounts"))


def test_scaled_exposure_and_unknown_preservation():
    q = "List all trades with closing gross exposure in millions. Preserve missing valuations."
    fields = {"millions": ["div", "$gross_usd", 1000000]}
    check_meaning(q, plan("trades", select=fields))
    for predicate in (
        ["gt", "$gross_usd", 0],
        ["not", ["missing", "$gross_usd"]],
        ["any", "marks", "m", True],
    ):
        with pytest.raises(ValueError, match="Keep unknown"):
            check_meaning(q, plan("trades", select=fields, where=predicate))
    check_meaning(
        q,
        plan(
            "trades",
            select=fields,
            where=["or", ["missing", "$gross_usd"], ["ge", "$gross_usd", 0]],
        ),
    )


@pytest.mark.parametrize("cue", ["preserving", "retaining", "keeping", "even when"])
def test_inflected_preservation(cue):
    question = f"List closing gross exposure by trade, {cue} missing valuations."
    with pytest.raises(ValueError, match="Keep unknown"):
        check_meaning(
            question,
            plan(
                "trades",
                select={"gross": "$gross_usd"},
                where=["not", ["missing", "$gross_usd"]],
            ),
        )


def test_incomplete_action_is_never_run():
    import asyncio
    from types import SimpleNamespace

    from demo.analyst import ask, completed_action

    class Client:
        async def call(self, op, **kw):
            assert op == "discover"
            return {
                "sources": [],
                "operations": ["query"],
                "months": ["2025-12-31"],
                "releases": ["h16demo"],
            }

    calls = []

    async def generate(messages):
        calls.append(True)
        return completed_action(
            SimpleNamespace(
                status="incomplete",
                incomplete_details=SimpleNamespace(reason="max_output_tokens"),
                output_text='{"operation":"query","arguments":{"plan":{}}}',
            )
        )

    response, history = asyncio.run(
        ask(Client(), "List groups", "h16demo", "2025-12-31", generate_fn=generate)
    )
    assert len(calls) == 1 and "output limit" in response["error"] and not history
