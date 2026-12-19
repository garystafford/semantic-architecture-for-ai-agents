"""Check the saved public trace fixtures and reject altered evidence offline."""

import json

import pytest

from evals.meridian.replay import QUESTIONS, TRACES, grade


@pytest.mark.parametrize("case", QUESTIONS)
def test_agent_trace(case):
    data = json.loads((TRACES / f"{case}.json").read_text())
    assert grade(case, data) == []
    events = data["events"]
    answer = events[-1]
    if case == "control":
        answer["text"] = answer["text"].replace(
            "E206A87F371FA753B", "E206A87F371FA753C"
        )
        expected = "Unsupported citation"
    elif case == "proposal":
        call = next(
            e for e in events if e["type"] == "call" and e["name"] == "project_credit"
        )
        call["arguments"]["additional_usd"] = 51_000_000
        expected = "Unexpected projection or inputs"
    else:
        answer["text"] = answer["text"].replace("$70 million", "$71 million")
        expected = "Missing expected dollar amounts"
    assert expected in grade(case, data)
