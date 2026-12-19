"""Exercise tool dispatch offline with scripted Responses API outputs."""

import json
import sys
from types import SimpleNamespace

from esi.agent import ask
from esi.data import generate
from esi.semantic import SemanticBank


def test_two_step_tool_flow(monkeypatch):
    def call(name, **params):
        item = SimpleNamespace(
            type="function_call", name=name, call_id=name, arguments=json.dumps(params)
        )
        return SimpleNamespace(output=[item])

    def create(**request):
        assert request["store"] is False
        last = request["input"][-1]
        if last.get("role") == "user":
            return call("find_entities", query="Meridian Global Holdings")
        assert last["type"] == "function_call_output"
        payload = json.loads(last["output"])
        if last["call_id"] == "find_entities":
            return call(
                "analyze_exposure",
                group_id=payload[0]["entity_id"],
                collateral_haircut_pct=30,
            )
        assert last["call_id"] == "analyze_exposure"
        assert payload["stressed_collateral_usd"] == 70_000_000
        assert payload["limit_breach_usd"] == 72_000_000
        assert len(payload["evidence"]) == 20
        return SimpleNamespace(output=[], output_text="complete")

    client = SimpleNamespace(responses=SimpleNamespace(create=create))
    monkeypatch.setitem(sys.modules, "openai", SimpleNamespace(OpenAI=lambda: client))
    assert (
        ask(SemanticBank(generate(1)), "Meridian stress test", "offline") == "complete"
    )
