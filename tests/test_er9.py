import json
from types import SimpleNamespace

import pytest

from esi.linkage.er9 import grade, predict
from esi.linkage.er9_api import Meter, estimate, price, request
from esi.linkage.er9_data import State, render
from esi.linkage.er9_policy import (
    STAGES,
    conventional,
    eligible,
    parse_document,
    validate,
    view,
)

X = ("customers", "C123")


@pytest.fixture
def case():
    c = {
        "id": "A",
        "country": "GB",
        "name": "North Holdings",
        "aliases": ["North Group"],
        "tax": "GB42",
        "reg": "567",
        "city": "Bath",
        "formed": "2000-01-01",
        "reviewed": "2025-09-15",
        "conflicts": [],
        "unique_ids": True,
        "signals": ["city", "name_or_alias", "incorporation"],
    }
    source = {
        "id": "C123",
        "name": "North Group",
        "country": "GB",
        "tax": "",
        "reg": "",
        "day": "2024-01-01",
        "formed": "2000-01-01",
        "city": "Bath",
    }
    doc = {
        "ref": "D1",
        "text": 'Local file C123. Legal name "North Holdings" registered in GB. Registry entry 567, tax number GB42. Effective 2024-01-01 through 2026-01-01. Status active.',
    }
    return {
        "candidates": [c],
        "source": source,
        "table": "customers",
        "reason": "stale",
        "stop": False,
        "document": doc,
        "history": {"verified": {}},
        "graph": {"contracts": [{"ref": "F", "anchor": "A"}], "ownership": []},
    }


def test_views_and_veto(case):
    assert set(view(case, "ER9a")["source"]) == {"name", "id"}
    assert "graph" not in view(case, "ER9b")
    assert "document" not in view(case, "ER9c")
    assert "document" in view(case, "ER9d")
    for s in STAGES:
        rec = conventional(case, s)
        assert validate(case, s, rec) == "A"
        assert not validate(case, s, dict(rec, candidate="invented"))
        assert not validate(case, s, dict(rec, citations=["A", "C123", "unknown"]))
        assert not validate(case, s, dict(rec, decision="abstain"))
        case["stop"] = True
        assert not eligible(case, s) and not validate(case, s, rec)
        case["stop"] = False
    case["source"]["tax"] = "GB43"
    assert all(not conventional(case, s) for s in STAGES)


@pytest.mark.parametrize(
    "field,replacement",
    [
        ("active", "revoked"),
        ("2026", "2024"),
        ("C123", "C999"),
        ("GB42", "GB55"),
        ("North Holdings", "Other"),
        ("567", "567, registry entry 123"),
    ],
)
def test_invalid_doc(case, field, replacement):
    case["document"]["text"] = case["document"]["text"].replace(field, replacement)
    assert not conventional(case, "ER9d")


def test_sibling_and_ambiguous(case):
    case["graph"]["contracts"].clear()
    case["graph"]["ownership"].append(
        {"entity": "A", "holder": "B", "right": "control"}
    )
    case["candidates"].append(
        dict(case["candidates"][0], id="B", reg="001", tax="GB77")
    )
    assert not any(conventional(case, s) for s in STAGES[:3])
    case["candidates"][0]["unique_ids"] = False
    assert not conventional(case, "ER9d")
    case["document"]["text"] += " Status inactive."
    assert not parse_document(case["document"])


def test_scope_and_budget(case, tmp_path):
    calls = []
    answer = conventional(case, "ER9a")

    def send(**kwargs):
        calls.append(kwargs)
        return SimpleNamespace(
            id="fake",
            model="fake",
            status="completed",
            output_text=json.dumps(answer),
            output=[],
            usage=SimpleNamespace(input_tokens=50, output_tokens=40, model_dump=dict),
        )

    client = SimpleNamespace(responses=SimpleNamespace(create=send))
    meter = Meter(client, tmp_path, 1)
    payload = request(case, "ER9a")
    meter.cap = price(payload)["reserve_nusd"]
    assert not payload["store"] and payload["reasoning"]["effort"] == "none"
    assert meter.call("bank", case, "ER9a") == answer
    with pytest.raises(RuntimeError):
        meter.call("bank", case, "ER9a")
    assert len(calls) == 1
    assert sum(row["calls"] for row in estimate({X: case}).values()) == 4


def test_pending_does_not_disappear(case, tmp_path):
    class Fake:
        calls = cost = 0

        def call(self, name, c, s):
            self.calls += 1
            return None if s in STAGES[:3] else conventional(c, s)

    fake = Fake()
    predict({X: case}, tmp_path / "wait", "mock", fake)
    assert fake.calls == 4
    assert json.loads((tmp_path / "wait/ER9d.jsonl").read_text())["accepted"] == "A"
    predict({X: case}, tmp_path / "ctrl", "ctrl")
    assert not (tmp_path / "ctrl/ER9b.jsonl").read_text()


def test_grader_wrong_accepted_link(case, tmp_path):
    class Book:
        material = frozenset()

        def aggregate(self, links, roots):
            return {"A": [1, 2, 3, 4]}, {}, {"A": 20}, set(), set()

    label = {
        "links": [[*X, None, "orphan"]],
        "group": {
            "root": "A",
            "members": ["A"],
            "assets": 0,
            "limit": 20,
            "totals": [1, 2, 3, 4],
        },
    }
    path = tmp_path / "truth"
    path.write_text(json.dumps(label))
    state = State(
        path,
        tmp_path,
        {"A": "A"},
        {X: None},
        {X: ("stale", [{"kyc": "A"}])},
        Book(),
        {},
        {},
        42,
        range(1),
    )
    render(state, {}, tmp_path / "expanded", 8)
    predict({X: case}, tmp_path / "ctrl", "mock")
    rows = grade(state, {X: case}, tmp_path / "ctrl", "mock", "control")
    assert rows[0]["safe"] and rows[1]["false_links"] == 1
    assert all(not row["safe"] for row in rows[1:])
