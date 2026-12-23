"""Functional contracts for the separate Harbor Credit 2.0 bank."""

from types import SimpleNamespace

import pytest
from rdflib import Graph, URIRef
from rdflib.namespace import RDFS

from hc16 import credit_catalog as catalog
from hc16.credit import rows_at, verify_paths
from hc16.credit_rules import (
    allocate,
    bank_amounts,
    capacity,
    decide,
    model_result,
    outstanding_cap,
    recognize,
)
from hc16.planner import Plan
from hc16.service import Denied, Service
from scripts.credit_data import extend
from scripts.h16_generate import build

DAY = "2025-12-31"


def plan(src, **kw):
    return Plan(
        release="h16v5bank", source=src, as_of=DAY, interpretation="Show records", **kw
    )


def test_reopen_credit_queries():
    for src in catalog.VIEWS:
        q = plan(src)
        assert Plan.model_validate_json(q.model_dump_json()) == q
    with pytest.raises(ValueError, match="credit_obligations"):
        plan("parties", select={"n": ["count", "obligations", "o", True]})
    with pytest.raises(ValueError, match="counts only"):
        plan("protection", measures={"total": ["sum", "remaining_minor"]})


def test_standby_terms_and_transfer():
    u = {"currency": "USD", "amount": 20, "purpose": "reserved"}
    assert capacity(100, 40, "USD", [u]) == (20, 40, 0)
    assert capacity(100, 40, "USD", [dict(u, purpose="independent")]) == (0, 60, 0)
    assert capacity(100, 60, "USD", [dict(u, purpose="converted")]) == (0, 40, 0)
    s = {
        "component": "commitment",
        "lender": "Harbor",
        "share_bp": 4000,
        "retained_bp": 4000,
        "recourse": 0,
    }
    assert bank_amounts(100, [s]) == (40, 40)
    assert bank_amounts(100, [dict(s, recourse=1)]) == (40, None)


def test_allocations_reconcile():
    legs = [{"obligation": k, "weight_bp": w} for k, w in [("a", 6000), ("b", 4000)]]
    assert allocate(100, legs) == {"a": 60, "b": 40}
    assert allocate(101, list(reversed(legs))) == {"a": 61, "b": 40}
    assert allocate(100, legs[:1]) == {"a": None}
    with pytest.raises(ValueError):
        allocate(100, legs + legs)


def test_limit_decision():
    limit = {"cap": 100, "authority": "Risk", "waiver_until": ""}
    assert decide(limit, 110, DAY) == (10, "breach")
    assert decide(limit, 90, DAY) == (0, "within limit")
    assert decide(limit, 100, DAY) == (0, "within limit")
    assert decide(limit, None, DAY) == (None, "review")
    assert decide(dict(limit, waiver_until=DAY), 110, DAY) == (10, "waived")


def test_one_cap_and_no_double_cover():
    event = {
        "valid_from": DAY,
        "recorded": DAY,
        "event": "p",
        "amount": 4,
        "action": "payment",
    }
    assert outstanding_cap({"amount": 10}, [event]) == 6
    assert recognize(10, 7, 6) == (3, 0)
    assert recognize(10, 7, 0) == (0, 3)
    assert recognize(10, None, 6) == (None, None)


def test_effective_and_known_dates():
    def role(who, when):
        return {
            "assignment": "r",
            "participant": who,
            "valid_from": "2025-12-30",
            "recorded": when,
        }

    data = {
        "roles_on_contract": [
            role("C", DAY + "T10:00:00Z"),
            role("D", "2026-01-02T20:00:00Z"),
            role("E", "2026-01-03T00:00:00Z"),
        ]
    }

    def answer(cut):
        return rows_at(data, DAY, cut)["roles_on_contract"][0]["participant"]

    assert answer(DAY) == "C"
    assert answer("2026-01-02") == "D"


def test_complete_graph_and_source_values():
    g = Graph()
    catalog.definitions(g)
    for _, kind, _, target, p in catalog.bindings():
        assert (URIRef(p), RDFS.domain, URIRef(catalog.BASE + kind)) in g
        assert (URIRef(p), RDFS.range, URIRef(catalog.BASE + target)) in g
    rows = [
        {
            "cap_id": "C",
            "direction": "received",
            "valid_from": DAY,
            "valid_until": DAY,
            "recorded": DAY,
        }
    ]
    graph = SimpleNamespace(run=lambda _: list(catalog.links("caps", rows)))
    assert verify_paths(graph, "h16v5bank", "caps", rows)
    with pytest.raises(ValueError, match="unverified"):
        verify_paths(graph, "h16v5bank", "caps", [dict(rows[0], direction="issued")])


def test_credit_permissions():
    service = object.__new__(Service)
    service.rt = SimpleNamespace(
        meta={"credit_releases": ["h16v5bank"], "releases": {"h16v5bank": {}}},
        domain=lambda _: "corporate",
    )
    for source in catalog.VIEWS:
        service.policy(plan(source), "analyst")
        for role in ["aggregate", "retail", "scenario", "relationship"]:
            with pytest.raises(Denied):
                service.policy(plan(source), role)


def test_cross_batch_and_stale_results():
    rows = extend(build(125, 8, 1616, "corporate"), 125, 1616)
    original = {p[4] for p in build(0, 1, 1616, "corporate")["parties"]}
    assert original.isdisjoint(p[4] for p in rows["parties"])
    assert any(p[2] in original for p in rows["roles_on_contract"])

    def records(t):
        return [dict(zip(catalog.FIELDS[t], x, strict=True)) for x in rows[t]]

    run = next(r for r in records("risk_runs") if r["valid_from"] == DAY)
    term = next(r for r in records("trade_terms") if r["netting"] == run["netting"])
    margin = next(r for r in records("margin_state") if r["netting"] == run["netting"])
    value = next(
        r
        for r in records("fair_values")
        if r["trade"] == term["trade"] and r["valued"] == DAY
    )
    opinion = next(r for r in records("opinions") if r["agreement"] == run["netting"])
    assert model_result(term, margin, value, opinion, [run], DAY) == run
    assert (
        model_result(
            term, margin, dict(value, signed=value["signed"] + 1), opinion, [run], DAY
        )
        is None
    )


def test_selected_company_projection(monkeypatch):
    import asyncio

    from demo import analyst

    async def model(messages, schema):
        assert schema["properties"]["source"]["enum"] == ["parties", "complex"]
        assert schema["properties"]["fields"]["items"]["enum"] == ["country", "name"]
        return '{"source":"parties","fields":["country","name"]}'

    monkeypatch.setattr(analyst, "generate", model)
    action = asyncio.run(
        analyst.local_projection(
            "Show name and country",
            {"parties": {"fields": ["country", "name"]}},
            "",
        )
    )
    assert analyst.parse_action(action)["arguments"]["plan"]["select"] == {
        "country": "$country",
        "name": "$name",
    }
    with pytest.raises(ValueError, match="legal name"):
        analyst.check_meaning("What is the legal name?", plan("accounts"))
