import pytest
from budget import OLD, prior
from sol_native.run import recover
from sol_native.grading import grade, provenance
from sol_native.review import preflight
from sol_native.answer_contract import citation_issues
from sol_native.contract import PROMPT
from evals.native.contract import POLICY
from copy import deepcopy


def test_carry():
    assert [x["requests"] for x in prior()] == [12, 16]
    assert PROMPT.startswith(POLICY)
    assert "inferences to []" in PROMPT
    assert "Meridian" not in PROMPT


def test_old_false_negative_is_now_flagged_by_both():
    events = recover(OLD / "0000.jsonl")
    answer = events[-1]["answer"]
    assert preflight(events)["citation_issues"] == ["source reference in inferences"]
    seen, proofs, _ = provenance(events)
    assert (
        not proofs
        and set(answer["inferences"]) <= set(answer["evidence"]) <= seen.keys()
    )
    case = dict(
        role="analyst",
        question=events[0]["question"],
        facts={},
        paths=[[]],
        sources=[],
        status="answered",
        entities=[],
        instruments=[],
        values={},
        limit_decision="exceeded",
    )
    assert (
        grade(events, case)["citation_issues"] == preflight(events)["citation_issues"]
    )
    local = deepcopy(events)
    local[-1]["answer"]["inferences"] = []
    assert (
        preflight(local)["citation_issues"]
        == grade(local, case)["citation_issues"]
        == []
    )
    assert not grade(local, case)[
        "mechanical_pass"
    ]  # unrelated financial key cannot pass
    assert len(answer["inferences"]) == 2


@pytest.mark.parametrize(
    "value,issue",
    [
        (None, "invalid inferences array"),
        ({}, "invalid inferences array"),
        ("bad", "invalid inferences array"),
        ([{}], "invalid inferences array"),
        (["fake"], "unknown proof ID"),
        (["ownership:2"], "source reference in inferences"),
    ],
)
def test_bad_proofs(value, issue):
    a = dict(
        status="answered",
        evidence=["ownership:2"],
        entities=[],
        instruments=[],
        inferences=value,
    )
    assert issue in citation_issues(a, {"ownership:2": {}}, {})


def test_supported_proof():
    proof = {"controls:P:R": {"rows": ["ownership:1", "ownership:2"]}}
    seen = {"ownership:1": {}, "ownership:2": {}}
    a = dict(
        status="answered",
        evidence=list(seen),
        inferences=list(proof),
        entities=[],
        instruments=[],
    )
    assert not citation_issues(a, seen, proof)
    a["evidence"].pop()
    assert "uncited proof support" in citation_issues(a, seen, proof)
    a["evidence"].append("ownership:3")
    assert "unsupported citations" in citation_issues(a, seen, proof)
