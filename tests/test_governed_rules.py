"""Regression cases for the approved Harbor Credit rule inventory."""

import sqlite3
from copy import deepcopy
from types import SimpleNamespace

import pytest
from rdflib import Graph, Literal, URIRef

from esi.enterprise.resolve import PARTIES, Resolver
from harbor import credit_catalog as catalog
from harbor.contract import active, effective, status
from harbor.credit import parent_chain_valid
from harbor.credit_rules import allocate, decide, snapshot_version
from harbor.edition import (
    BINDINGS,
    POLICY,
    REFERENCE,
    RESTRICTED,
    compute,
    filing_at,
    measure_names,
    reporting_policy,
    validate_policy,
    validate_private,
)
from harbor.native import Reader
from harbor.planner import total
from harbor.semantics import distribute, evidence_ledger
from harbor.service import Denied, Service, scenario
from harbor.stream import Stream
from scripts.credit_shapes import validate_definitions

DAY = "2025-12-31"
RULES = POLICY["rules"]


def change(monkeypatch, section, key, value):
    monkeypatch.setitem(RULES[section], key, value)
    validate_policy(POLICY, BINDINGS, REFERENCE)


@pytest.mark.parametrize("early,key", [("", "scheduledEnd"), (DAY, "earlyEnd")])
def test_maturity_and_validity_are_independent(monkeypatch, early, key):
    row = {
        "start": "2025-12-30",
        "end": DAY if not early else "2026-01-03",
        "early": early,
        "state": "live",
        "valid_until": DAY,
        "recorded": DAY,
    }
    assert [
        status(row, d) for d in ("2025-12-29", "2025-12-30", DAY, "2026-01-01")
    ] == ["future", "active", "active", "expired"]
    assert status(dict(row, state="cancelled"), DAY) == "cancelled"
    change(monkeypatch, "calendar", key, "exclusive")
    assert active(row, DAY, DAY) and status(row, DAY) == "expired"
    with reporting_policy(False):
        assert status(row, DAY) == "active"


def test_revisions_and_conflicts():
    a = {"recorded": DAY + "T20:10:00Z", "v": 1}
    b = {"recorded": "2026-01-02", "v": 2}
    assert effective([a, b], DAY, DAY) == [a]
    assert effective([a, b], DAY, "2026-01-02") == [b]
    with pytest.raises(ValueError):
        effective([a, dict(a, v=3)], DAY, DAY)


def test_resolution_clock_and_private_thresholds():
    master = {
        "_id": "party",
        "jurisdiction": "US",
        "legal_name": "Alpha Motors Ltd",
        "aliases": [],
        "registration": "ABC",
        "tax_id": "123",
        "address": {"postal": "001", "city": "Boston"},
        "incorporated": "1990-01-01",
    }
    values = [
        "id",
        "Alpha Motors",
        "US",
        "",
        "",
        "001",
        "1990-01-01",
        "Boston",
        "2023-01-01",
    ]
    row = dict(zip(PARTIES["borrowers"], values, strict=True))
    resolver = Resolver([master], RESTRICTED["resolution"])
    assert resolver.match("borrowers", row, as_of="2024-01-01")[0] == "matched"
    assert resolver.match("borrowers", row, as_of=DAY)[2] == "stale_without_identifier"
    controls = deepcopy(RESTRICTED)
    controls["resolution"]["name"] = 100
    validate_private(controls)
    assert (
        Resolver([master], controls["resolution"]).match(
            "borrowers", row, as_of="2024-01-01"
        )[0]
        == "review"
    )


def test_cross_partition_identity_and_control():
    reader = object.__new__(Reader)
    reader.manifest = {"credit": "release", "parts": {"0": {}, "1": {}}}
    rows = [
        {"parties": ["parent"], "edges": [("parent", "child")], "claims": []},
        {"parties": ["child"], "edges": [], "claims": ["child"]},
    ]
    reader.read_part = lambda i, tables: {k: rows[i][k] for k in tables}
    assert reader.covers() == {0: [0, 1]}
    union = reader.read_cover(0, rows[0])
    assert union["edges"] == [tuple(union["parties"])] and union["claims"] == ["child"]
    reader.manifest.pop("credit")
    assert reader.covers() == {0: [0], 1: [1]}


def test_location_replacement_and_conflict():
    original = {
        "event": "a",
        "designation": "primary",
        "role": "registration",
        "approved": True,
    }
    correction = dict(original, event="b", replaces="a")
    assert filing_at([original, correction], "registration") == correction
    assert filing_at([original, dict(original, event="b")], "registration") is None


def test_ledger_admission(monkeypatch):
    args = (
        {"opening": 5, "currency": "USD"},
        None,
        [{"seq": 1, "delta": -9, "booked": DAY, "recorded": DAY, "currency": "USD"}],
        DAY,
        DAY,
        True,
    )
    assert evidence_ledger(*args)[:2] == (-4, -4)
    change(monkeypatch, "ledger", "reconstruction", False)
    assert evidence_ledger(*args)[:2] == (-4, None)


def test_allocations_tie_and_conservation(monkeypatch):
    weights = [
        {
            "branch": x,
            "weight_bp": 5000,
            "authority": "ok",
            "drawn_usd": 0,
            "obligation": x,
        }
        for x in "ab"
    ]

    def branches():
        return {
            r["branch"]: r["allocated_usd"]
            for r in distribute({"undrawn_usd": 1}, weights, weights)
        }

    assert branches() == allocate(1, weights) == {"a": 1, "b": 0}
    change(monkeypatch, "allocation", "branchTie", "descending")
    change(monkeypatch, "allocation", "obligationTie", "descending")
    assert branches() == allocate(1, weights) == {"a": 0, "b": 1}
    assert sum(allocate(-77, weights).values()) == -77


def test_parent_limit_no_implicit_rollup():
    a, b = {"parent_limit": "b"}, {"parent_limit": ""}
    assert parent_chain_valid(a, {"a": a, "b": b})
    assert not parent_chain_valid(a, {"a": a})
    assert not parent_chain_valid(a, {"a": a, "b": {"parent_limit": "a"}})


def test_waiver_and_cap(monkeypatch):
    limit = {"authority": "signed", "cap": 50, "waiver_until": DAY}
    assert decide(limit, 50, DAY) == (0, "within limit")
    assert decide(limit, 51, DAY) == (1, "review")
    change(monkeypatch, "limits", "waiverEnd", "exclusive")
    assert decide(limit, 51, DAY) == (1, "breach")
    assert decide(dict(limit, authority=""), 51, DAY) == (None, "review")


def test_scenario_limit(monkeypatch):
    r = {"scope": "group", "gross_usd": 100, "undrawn_usd": 80, "limit_usd": 60}
    assert scenario(r, 50, True)["breach"] is False
    change(monkeypatch, "scenario", "maximum", 40)
    with pytest.raises(ValueError):
        scenario(r, 50, True)
    assert scenario(r, 40, True)["excess_usd"] == 8


def test_recognition_and_netting():
    assert compute("collateral", "haircut", value=101, haircut=1000) == 90
    assert (
        compute("collateral", "portion", remaining=50, ceiling=60, uncovered=20) == 20
    )
    assert compute("protection", "eligibleShare", principal=101, percent_bp=5000) == 50
    assert compute("netting", "net", signed=-8) == 0
    assert compute("netting", "offset", positive=100, netted=20) == 80
    assert compute("netting", "offset", positive=100, netted=None) is None


def test_snapshot_is_order_stable_and_sensitive():
    terms, margin, marks = [
        {field: "a" for field in c["fields"]} for c in RULES["snapshot"]["components"]
    ]
    t2, m2 = dict(terms, trade="b"), dict(marks, trade="b")
    before = snapshot_version([terms, t2], margin, [marks, m2])
    assert before == snapshot_version(
        [t2, terms], dict(margin, recorded=DAY), [m2, marks]
    )
    assert before != snapshot_version(
        [terms, t2], dict(margin, variation=100), [marks, m2]
    )


@pytest.mark.parametrize("values", [[], [1, 2], [None, 2]])
def test_stream_and_batch(values):
    s = Stream(SimpleNamespace(group_by=[], measures={"x": ["sum", "n"]}))
    for v in values:
        s.append({"n": v, "_ref": [0]})
    assert s.result()[0]["x"] == total("sum", values)


def test_public_rules_complete_and_no_private_controls():
    graph = Graph()
    catalog.definitions(graph)
    validate_definitions(graph)

    def iri(k):
        return URIRef(catalog.BASE + k)

    assert (
        iri("rule.calendar"),
        iri("parameter.scheduledEnd"),
        Literal("inclusive"),
    ) in graph
    assert "stale_without_identifier" not in graph.serialize(format="nt")
    assert "corporate-summary" not in graph.serialize(format="nt")
    graph.remove(
        (iri("measure.group_decisions"), iri("appliesRule"), iri("rule.calendar"))
    )
    with pytest.raises(ValueError):
        validate_definitions(graph)


def test_explanations_by_field():
    assert measure_names({"name"}) == []
    assert set(
        measure_names({"grade", "gross_usd", "members", "primary_drawn_usd"})
    ) == {"ratings", "gross", "membership", "balances"}


@pytest.mark.parametrize("section", list(RULES))
def test_missing_rule_rejected(section):
    p = deepcopy(POLICY)
    del p["rules"][section]
    with pytest.raises(ValueError):
        validate_policy(p, BINDINGS, REFERENCE)


def test_summary_floor_and_overlap(monkeypatch):
    db = sqlite3.connect(":memory:")
    db.execute("CREATE TABLE releases(audience,cohort,measure,version,at)")

    def release(ids):
        Service.disclosure(None, db, ids, "gross", "v1")

    with pytest.raises(Denied):
        release(range(4))
    release(range(5))
    release(range(5))
    with pytest.raises(Denied):
        release(range(1, 6))
    monkeypatch.setitem(RESTRICTED["disclosure"], "minimum", 6)
    with pytest.raises(Denied):
        release(range(5))
    db.close()


def test_inactive_signed_member_blocks_assessment():
    from harbor.credit import groups

    member = {
        "membership": "M",
        "scope_id": "s",
        "subject_id": "p",
        "member_id": "b",
        "mode": "list",
        "authority": "risk",
        "decision": "approved",
        "review_due": DAY,
    }
    limit = {
        "decision_id": "l",
        "scope_id": "s",
        "basis": "commitment",
        "currency": "USD",
        "cap": 50,
        "parent_limit": "",
        "authority": "risk",
        "waiver_until": "",
    }
    data = {"perimeters": [member], "credit_limits": [limit], "edges": [], "fx": []}
    people = {"p": {"legal_name": "Parent", "ownership_issue": None}}

    def run():
        return next(
            groups(
                data,
                {("subjects", "p"): "p", ("subjects", "b"): "b"},
                DAY,
                DAY,
                {},
                people,
                {"p": set()},
                set(),
                None,
                catalog.policy_terms(),
            )
        )

    assert run()["status"] == "review" and run()["observed_minor"] is None
    people["b"] = {"legal_name": "Member", "ownership_issue": None}
    assert run()["observed_minor"] == 0


def test_missing_selected_base_cannot_fall_back():
    row = {
        "_credit": True,
        "gross_usd": 100,
        "limit_usd": 30,
        "scope": "group",
        "undrawn_usd": 70,
    }
    with pytest.raises(ValueError, match="incomplete exposure"):
        scenario(row, 100, True)
    assert scenario(row, 0, True)["hypothetical_usd"] == 100


def test_coverage_calendar_and_identity_ties(monkeypatch):
    from harbor.edition import identity_at, prior_close

    months = REFERENCE["months"]
    assert prior_close(months[1], months) == months[0]
    change(monkeypatch, "control", "priorCloses", 2)
    assert prior_close(months[1], months) is None
    assert prior_close(months[2], months) == months[0]
    with pytest.raises(ValueError, match="conflicting"):
        identity_at([(DAY, DAY, DAY, "a"), (DAY, DAY, DAY, "b")], DAY, DAY)


def test_participation_formula_changes_in_approved_parameters(monkeypatch):
    from harbor.credit_rules import bank_amounts

    shares = [
        {
            "lender": "Harbor",
            "component": "commitment",
            "share_bp": 5000,
            "retained_bp": 5000,
            "recourse": False,
        }
    ]
    assert bank_amounts(3, shares) == (2, 2)
    for k, f in (("gross", "share_bp"), ("retained", "retained_bp")):
        monkeypatch.setitem(RULES["participation"], k, ["floorShare", "amount", f])
    validate_policy(POLICY, BINDINGS, REFERENCE)
    assert bank_amounts(3, shares) == (1, 1)
    monkeypatch.setitem(RULES["participation"], "gross", ["exec", "arbitrary"])
    with pytest.raises(ValueError):
        validate_policy(POLICY, BINDINGS, REFERENCE)


def test_capacity_charges(monkeypatch):
    from harbor.credit_rules import capacity

    use = [{"purpose": "converted", "currency": "USD", "amount": 15}]
    assert capacity(20, 10, "USD", use) == (0, 10, 0)
    change(monkeypatch, "capacity", "extraReservedUses", ["converted"])
    assert capacity(20, 10, "USD", use) == (15, 0, 5)


def test_role_controls_can_only_narrow():
    controls = deepcopy(RESTRICTED)
    controls["disclosure"]["dimensions"] = ["$region"]
    validate_private(controls)
    controls["disclosure"]["dimensions"].append("$party")
    with pytest.raises(ValueError):
        validate_private(controls)


def test_mixed_definition_coverage():
    from harbor.edition import explanation

    names = measure_names(
        {"balance", "country", "control_path", "gross_usd", "collateral_usd"}
    )
    for k in ("ledger", "location", "membership", "gross", "collateral"):
        assert k in names
        assert explanation(k, DAY, DAY)["rules"]


def test_reference_replay():
    from harbor.vocabulary import code, dimensions

    for name, values in dimensions(DAY).items():
        assert values and code(name, values[0], DAY) == values[0]


def test_reject_missing_calendar_and_overlapping_definition():
    p = deepcopy(POLICY)
    p["measures"]["group_decisions"]["applies"] = "identity"
    with pytest.raises(ValueError):
        validate_policy(p, BINDINGS, REFERENCE)


def test_discovery_reflects_restricted_members(monkeypatch):
    from contextlib import nullcontext

    from harbor.contract import reference

    service = object.__new__(Service)
    service.rt = SimpleNamespace(
        meta={"releases": {}, "catalog": "test"},
        version="v",
        gid="g",
        check=lambda: None,
        graph=lambda _: SimpleNamespace(reference=reference),
    )
    service.authorize = lambda _: ("reader", "analyst", "session")
    service.tx = lambda: nullcontext(SimpleNamespace(execute=lambda *a: None))
    service.current = lambda *a: None

    def scopes(source):
        return service.call({}, "discover", {"source": source}, "REST").get(
            "subject_scopes", {}
        )

    assert "group_members" in scopes("allocations")
    monkeypatch.setitem(RESTRICTED["disclosure"], "memberSources", ["parties"])
    assert "group_members" not in scopes("allocations")
    assert "group_members" in scopes("parties")


def test_aggregate_vocabulary_is_restricted(monkeypatch):
    from harbor.vocabulary import aggregate_contract

    monkeypatch.setitem(RESTRICTED["disclosure"], "dimensions", ["$region"])
    assert set(aggregate_contract(DAY)["dimensions"]) == {"region"}


def test_ambiguous_report_requires_clarification():
    import asyncio
    import json

    from demo.credit_questions import choose

    async def pick(*args, **kwargs):
        return '{"report":"Limit breaches"}'

    action = asyncio.run(
        choose(
            "Did an acquisition cause a breach?",
            {"group_decisions": {}},
            False,
            True,
            pick,
        )
    )
    assert json.loads(action)["operation"] == "clarify"


def test_rating_priority_ties_and_withdrawal(monkeypatch):
    from harbor.semantics import grade

    first = {
        "review": "a",
        "grade": "A",
        "effective": DAY,
        "recorded": DAY + "T08:00:00Z",
        "scale": "HC-6-v1",
        "state": "active",
        "replaces": "",
    }
    later = dict(first, review="b", grade="BBB+", recorded=DAY + "T09:00:00Z")
    assert grade([first, later], [], DAY, DAY, "company") == (None, "tied reviews")
    change(monkeypatch, "review", "priority", ["effective", "recorded"])
    assert grade([first, later], [], DAY, DAY, "company") == ("BBB+", None)
    assert grade([first, dict(later, state="withdrawn")], [], DAY, DAY, "company") == (
        None,
        "withdrawn",
    )


def test_coverage_eligibility_and_denominator():
    from harbor.credit import required_run

    assert not required_run(False, {"decision": "approved"})
    assert not required_run(True, None)
    assert required_run(True, {"decision": "approved"})
    assert compute("coverage", "coveragePct", eligible=546, population=627) == 87.08
    assert compute("coverage", "coveragePct", eligible=0, population=0) is None


def test_narrative_cannot_override_calculation():
    p = deepcopy(POLICY)
    p["scenario"]["rounding"] = "apply twice"
    with pytest.raises(ValueError, match="rounding"):
        validate_policy(p, BINDINGS, REFERENCE)
