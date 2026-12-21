"""Protocol transport only. A local stub emits a catalog request and stops."""

from types import SimpleNamespace
import pytest
from .contract import MODEL, QUESTIONS, dump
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
                output=[
                    SimpleNamespace(
                        type="function_call",
                        name="catalog",
                        call_id="mock",
                        arguments=dump({"request": "{}"}),
                    )
                ]
                if self.count == 1
                else [],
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
