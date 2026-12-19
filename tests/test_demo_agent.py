"""Offline tests for the shared model loop and public web trace."""

import json
from types import SimpleNamespace

import pytest

from demo.agent import api_key
from esi.agent import MAX_ROUNDS, LoopError, Turn, ask, project
from esi.data import generate
from esi.semantic import SemanticBank


def client_for(create):
    return SimpleNamespace(responses=SimpleNamespace(create=create))


def call(tool, call_id, **args):
    item = SimpleNamespace(
        type="function_call", name=tool, call_id=call_id, arguments=json.dumps(args)
    )
    return SimpleNamespace(output=[item], status="completed")


def test_call_result_pairs_and_dynamic_follow_up():
    events = []
    requests = []

    def create(**params):
        assert params["store"] is False
        messages = params["input"]
        requests.append(messages)
        last = messages[-1]
        if len(messages) == 1:
            return call("find_entities", "search", query="Meridian Global Holdings")
        assert last["type"] == "function_call_output"
        payload = json.loads(last["output"])
        if last["call_id"] == "search":
            return call(
                "analyze_exposure",
                "analysis",
                group_id=payload[0]["entity_id"],
                collateral_haircut_pct=30,
            )
        if last["call_id"] == "analysis":
            assert payload["stressed_collateral_usd"] == 70_000_000
            return call(
                "project_credit",
                "proposal",
                group_id=json.loads(messages[2]["output"])[0]["entity_id"],
                additional_usd=50_000_000,
                proposed_limit_usd=350_000_000,
            )
        assert payload["projected_excess_usd"] == 22_000_000
        assert payload["current_excess_usd"] == 72_000_000
        return SimpleNamespace(output=[], output_text="Final answer")

    answer = ask(
        SemanticBank(generate(1)),
        "Run a scenario",
        "offline",
        client=client_for(create),
        emit=events.append,
    )
    assert answer == "Final answer"
    assert [e["type"] for e in events] == ["request", "call", "result"] * 3 + [
        "request",
        "answer",
    ]
    for i, activity in enumerate(["search", "analysis", "proposal"]):
        start, finish = events[3 * i + 1 : 3 * i + 3]
        assert start["call_id"] == finish["call_id"] == activity
        assert json.loads(requests[i + 1][-1]["output"]) == finish["result"]


def test_validation_and_loop_limit():
    events = []

    def create(**params):
        return call(
            "analyze_exposure", "bad", group_id="unknown", collateral_haircut_pct=0
        )

    with pytest.raises(LoopError):
        ask(
            SemanticBank(generate(1)),
            "Question",
            "offline",
            client=client_for(create),
            emit=events.append,
        )
    results = [e for e in events if e["type"] == "result"]
    assert len(results) == MAX_ROUNDS
    assert all("error" in e["result"] for e in results)


def test_tool_allowlist_and_scenario_parameters():
    turn = Turn(SemanticBank(generate(1)))
    group = turn.run("find_entities", {"query": "Meridian Global Holdings"})[0][
        "entity_id"
    ]
    for name, args in [
        ("unknown", {}),
        (
            "project_credit",
            {"group_id": group, "additional_usd": 1, "proposed_limit_usd": None},
        ),
        ("analyze_exposure", {"group_id": group, "collateral_haircut_pct": 101}),
        (
            "analyze_exposure",
            {"group_id": group, "collateral_haircut_pct": 0, "graph": "not-permitted"},
        ),
    ]:
        with pytest.raises(ValueError):
            turn.run(name, args)
    with pytest.raises(ValueError):
        project({"status": "incomplete_review_required"}, 0, None)
    report = turn.run(
        "analyze_exposure", {"group_id": group, "collateral_haircut_pct": 0}
    )
    for x, y in [(-1, None), (True, None), (15, 0), (2, False), (1.5, 1)]:
        with pytest.raises(ValueError):
            project(report, x, y)
    assert project(report, 0, 322_000_000)["projected_margin_usd"] == 0
    assert project(report, 25_000_000, None)["projected_excess_usd"] == 97_000_000


def test_server_credential_source(monkeypatch, tmp_path):
    env = tmp_path / ".env"
    env.write_text('OTHER=ignore\nexport OPENAI_API_KEY="fixture" # test\n')
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setenv("ESI_OPENAI_ENV_FILE", str(env))
    assert api_key() == "fixture"
    monkeypatch.setenv("OPENAI_API_KEY", "explicit")
    assert api_key() == "explicit"


def test_never_expose_response_items_in_events():
    events = []
    private = SimpleNamespace(type="reasoning", encrypted_content="hidden")

    def create(**params):
        if len(params["input"]) == 1:
            reply = call("find_entities", "one", query="Meridian")
            reply.output.insert(0, private)
            return reply
        assert params["input"][1] is private
        return SimpleNamespace(output=[], output_text="Please specify the legal name.")

    ask(
        SemanticBank(generate(1)),
        "Which Meridian?",
        "offline",
        client=client_for(create),
        emit=events.append,
    )
    assert "hidden" not in json.dumps(events)


@pytest.mark.parametrize("model", ["gpt-6-luna", "gpt-5.4-mini", "gpt-6.3-astra"])
def test_trace_matches_requested_effort(model):
    events = []

    def create(**params):
        assert params["reasoning"]["effort"] == events[-1]["reasoning_effort"] == "low"
        assert params["model"] == events[-1]["model"] == model
        return SimpleNamespace(output=[], output_text="Done")

    ask(None, "test", model, client=client_for(create), emit=events.append)


def test_citations_are_checked_against_the_enterprise_report():
    from esi.agent import check_references

    report = {
        "control_sources": [{"source_id": "E206A87F371FA753B"}],
        "evidence": [{"id": "FC9D7D96F0A0E83CD"}],
        "by_company": [
            {
                "kyc_id": "K41C2E6C503760455",
                "rating": {"review_id": "V809A871616C5F64A"},
            }
        ],
    }
    valid = "FC9D7D96F0A0E83CD E206A87F371FA753B K41C2E6C503760455 V809A871616C5F64A"
    assert check_references(valid, [report]) == (valid, [])
    text, unknown = check_references(valid + " **FC9D7D96E0A0E83CD**", [report])
    assert text == valid + " **[unverified ID removed]**"
    assert unknown == ["FC9D7D96E0A0E83CD"]
