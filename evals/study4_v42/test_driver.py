"""Protocol transport only. A local stub emits a catalog request and stops."""

from types import SimpleNamespace
import pytest
from .contract import MODEL, QUESTIONS, dump, Halt, Invalid
from .run import Ledger, _attempt
from .tools import Session, specs


@pytest.mark.parametrize("arm", "ABE")
@pytest.mark.parametrize("case", list(QUESTIONS))
def test_transport(tmp_path, arm, case):
    class Stub:
        count = 0

        def create(self, **payload):
            assert payload["store"] is False
            assert payload["input"][0]["content"] == QUESTIONS[case]
            assert payload["tools"] == specs(arm)
            assert "max_output_tokens" not in payload
            if self.count:
                assert payload["input"][-1]["type"] == "function_call_output"
                assert "e3_phase12_support" in payload["input"][-1]["output"]
            self.count += 1
            return SimpleNamespace(
                status="completed",
                model=MODEL,
                service_tier="default",
                reasoning=SimpleNamespace(effort="medium"),
                output=(
                    [
                        SimpleNamespace(
                            type="function_call",
                            name="catalog",
                            call_id="mock",
                            arguments=dump({"request": "{}"}),
                        )
                    ]
                    if self.count == 1
                    else []
                ),
                usage=SimpleNamespace(input_tokens=0, output_tokens=0),
            )

    session = Session(arm, None, tmp_path / "sandbox", "local")
    local = SimpleNamespace(responses=Stub())
    ledger = Ledger(6530000)
    assert (
        _attempt(arm, case, session, local, ledger, tmp_path / "test.jsonl")
        == "missing_submission"
    )
    assert ledger.spent == ledger.held == 0
    assert local.responses.count == 2


@pytest.mark.parametrize(
    "code, expected", [(1292, Invalid), (1525, Invalid), (1045, Halt), (2013, Halt)]
)
def test_lending_statement_failure_classification(code, expected, monkeypatch):
    from types import SimpleNamespace
    import pymysql
    from evals.study4_v42.sources import Native

    def fail(plan):
        raise pymysql.err.OperationalError(code, "synthetic diagnostic")

    native = Native()
    monkeypatch.setattr(native, "_read", fail)
    with pytest.raises(expected) as captured:
        list(native.read(SimpleNamespace(source="lending")))
    assert "synthetic diagnostic" not in str(captured.value)


def test_unbounded_driver_recovers_and_accepts_late_submission(tmp_path, monkeypatch):
    """Extend both elapsed time and request count, including a failed first query."""
    import json
    from . import run
    from .sources import StatementError

    clock = [10.0]
    monkeypatch.setattr(run.time, "monotonic", lambda: clock[0])

    class SessionStub:
        committed = False

        def call(self, name, args):
            if name == "read":
                raise StatementError("lending", 1525)
            if name == "submit":
                self.committed = True
                return {"committed": "fixture"}
            return {}

    class Stub:
        n = 0

        def create(self, **payload):
            assert "timeout" not in payload
            self.n += 1
            clock[0] += 20
            if self.n == 2:
                assert "1525" in payload["input"][-1]["output"]
            assert self.n <= 30
            return SimpleNamespace(
                status="completed",
                model=MODEL,
                service_tier="default",
                reasoning=SimpleNamespace(effort="medium"),
                output=[
                    SimpleNamespace(
                        type="function_call",
                        name=(
                            "read"
                            if self.n == 1
                            else "submit" if self.n == 30 else "catalog"
                        ),
                        arguments=dump({"request": "{}"}),
                        call_id=str(self.n),
                    )
                ],
                usage=SimpleNamespace(input_tokens=1, output_tokens=1),
            )

    model = Stub()
    log = tmp_path / "attempt.jsonl"
    ledger = Ledger(12000000)
    assert (
        _attempt(
            "A", "S0", SessionStub(), SimpleNamespace(responses=model), ledger, log
        )
        == "submitted"
    )
    assert model.n == 30 and clock[0] == 610 and ledger.spent == 375 and not ledger.held
    assert [
        x["code"]
        for x in map(json.loads, log.read_text().splitlines())
        if x["event"] == "statement_error"
    ] == [1525]


@pytest.mark.parametrize("arm", "ABE")
def test_session_still_usable_after_five_minutes(tmp_path, arm):
    import polars as pl

    s = Session(arm, None, tmp_path / arm, "fixture")
    s.start -= 3600
    h = s.put(
        pl.DataFrame({"buffer_id": ["b"], "buffer_usd": [100]}),
        {},
        direct="buffers",
        source="risk",
    )
    assert s.call("preview", {"handle": h})["rows"] == 1
    assert (
        s.call(
            "work", {"handles": [h], "op": "filter", "where": ["gt", "buffer_usd", 0]}
        )["rows"]
        == 1
    )
