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


def test_graph_policy_required_and_used():
    base = catalog.BASE
    expected = catalog.policy_terms()
    triples = [(base + "policy", base + k, v) for k, v in expected.items()]
    graph = SimpleNamespace(run=lambda _: triples)
    rules = catalog.read_policy(graph)
    use = {"currency": "USD", "purpose": rules["reservedUse"], "amount": 20}
    assert capacity(100, 40, "USD", [use], rules["reservedUse"]) == (20, 40, 0)
    triples[:] = [t for t in triples if not t[1].endswith("reservedUse")]
    with pytest.raises(ValueError, match="policy edition"):
        catalog.read_policy(graph)
    triples.append((base + "policy", base + "reservedUse", "independent"))
    with pytest.raises(ValueError, match="policy edition"):
        catalog.read_policy(graph)


def test_shape_rejects_duplicate_versions_and_wrong_endpoint(monkeypatch):
    from scripts.credit_shapes import validated_links

    cap = {
        "cap_id": "C",
        "direction": "received",
        "valid_from": DAY,
        "valid_until": DAY,
        "recorded": DAY,
    }
    triples = validated_links("caps", [cap])
    with pytest.raises(ValueError, match="duplicate"):
        validated_links("caps", [cap, cap])
    monkeypatch.setattr(
        catalog, "links", lambda *_: [(s, p, "urn:other:party") for s, p, o in triples]
    )
    with pytest.raises(ValueError, match="shapes"):
        validated_links("caps", [cap])


def test_portfolio_reprices_whole_set_and_checks_authority():
    from hc16.credit_rules import portfolio_result
    from scripts.credit_data import contracts

    rows = extend(contracts(0, 8, 1616, "corporate"), 0, 1616)

    def records(t):
        return [dict(zip(catalog.FIELDS[t], r, strict=True)) for r in rows[t]]

    rules = catalog.policy_terms()
    for run in records("risk_runs"):
        if run["valid_from"] != DAY:
            continue
        net = run["netting"]
        terms = [t for t in records("trade_terms") if t["netting"] == net]
        if len(terms) != 2:
            continue
        opinion = next(r for r in records("opinions") if r["agreement"] == net)
        if not opinion["eligible"]:
            continue
        margin = next(r for r in records("margin_state") if r["netting"] == net)
        values = [
            r
            for r in records("fair_values")
            if r["valued"] == DAY and r["trade"] in {t["trade"] for t in terms}
        ]
        assert min(r["signed"] for r in values) < 0 < max(r["signed"] for r in values)

        def resolve(marks, legal, terms=terms, margin=margin, run=run):
            return portfolio_result(terms, margin, marks, legal, [run], DAY, rules)

        assert resolve(values[::-1], opinion) == (True, run)
        assert resolve(values[:1], opinion) == (False, None)
        assert resolve(values, dict(opinion, eligible=0)) == (False, None)
        values[0]["signed"] += 1
        assert resolve(values, opinion) == (True, None)
        return
    pytest.fail("missing offsetting trades")


def test_group_change_follows_control_not_signed_list():
    from scripts.credit_data import contracts

    rows = extend(contracts(0, 20, 1616, "corporate"), 0, 1616)
    _, buyer, target, _, _, start, *_ = next(
        e for e in rows["edges"] if e[0].startswith("Acq")
    )
    parties = {p[0]: p[4] for p in rows["parties"]}
    ids = {r[3]: r[0] for r in rows["subjects"]}
    assert "2025-11-30" < start <= DAY
    listed = {
        r[3]
        for r in rows["perimeters"]
        if r[2] == ids[parties[buyer]] and r[4] == "control"
    }
    assert ids[parties[buyer]] in listed and ids[parties[target]] not in listed


def test_exposure_scenario_preserves_missing_evidence_and_permissions():
    from hc16.service import displayed

    p = plan("groups", reduction_pct=10)
    row = {"gross_usd": 1200, "undrawn_usd": 500, "limit_usd": None, "scope": "group"}
    answer = displayed({"_scope": row}, p)
    assert answer["hypothetical_usd"] == 1150
    assert (
        answer["projected_breach"] is None and answer["projected_headroom_usd"] is None
    )
    row.update(undrawn_usd=None, limit_usd=1175)
    assert displayed({"_scope": row}, p)["hypothetical_usd"] is None
    with pytest.raises(ValueError):
        plan("groups", reduction_pct=101)
    service = object.__new__(Service)
    service.rt = SimpleNamespace(
        meta={"releases": {p.release: {}}}, domain=lambda _: "corporate"
    )
    for role in ["scenario", "aggregate", "relationship"]:
        with pytest.raises(Denied):
            service.policy(p, role)


def test_group_scenario_binds_requested_percentage():
    from demo.analyst import parse_action
    from demo.credit_questions import bind, options

    fields = [
        "name",
        "country",
        "grade",
        "members",
        "gross_usd",
        "undrawn_usd",
        "limit_usd",
        "headroom_usd",
    ]
    catalogs = {"groups": {"fields": fields}}
    choices = options(catalogs, True, False)

    def query(text):
        return bind(text, "Group scenario", choices, catalogs, True)

    assert (
        parse_action(query("Cut unused commitments by 17%"))["arguments"]["plan"][
            "reduction_pct"
        ]
        == 17
    )
    assert query("Increase undrawn by 10%") is None
    assert query("Cut the limit by 10%") is None
    assert query("Cut unused by 3.5%") is None


def test_guarantor_default_caps_two_borrowers_once():
    from collections import defaultdict

    from hc16.credit import protection

    million = 100_000_000
    data = defaultdict(list)
    debts = {}
    for party, principal in [("A", 6), ("B", 4)]:
        data["parties"].append(
            {"registration": party, "party": party, "legal_name": party}
        )
        debts[party] = {
            "principal_minor": principal * million,
            "currency": "USD",
            "creditor": "Harbor",
            "facility": "F" + party,
            "_parties": {party},
            "_evidence": {"accounts": [party]},
        }
        data["coverages"].append(
            {
                "agreement": "G",
                "coverage": "cover" + party,
                "cap_id": "shared",
                "obligation": party,
                "percent_bp": 10000,
                "component": "principal",
                "priority": principal,
            }
        )
    data["parties"].append(
        {"registration": "regC", "party": "C", "legal_name": "Company C"}
    )
    data["roles_on_contract"] = [
        {
            "agreement": "G",
            "assignment": "1",
            "participant": "regC",
            "role": "provider",
        },
        {
            "agreement": "G",
            "assignment": "2",
            "participant": "Harbor",
            "role": "beneficiary",
        },
    ]
    data["caps"] = [
        {
            "cap_id": "shared",
            "amount": 5 * million,
            "currency": "USD",
            "direction": "received",
            "trigger": "default",
        }
    ]
    data["guarantee_register2"] = [
        {"agreement": "G", "event": "issue", "trigger": "default"}
    ]
    data["opinions"] = [
        {
            "agreement": "G",
            "opinion": "op",
            "expires": DAY,
            "basis": "principal",
            "jurisdiction": "home",
            "eligible": 1,
        }
    ]

    def answer():
        (result,) = protection(data, debts, DAY, catalog.policy_terms())
        return result

    row = answer()
    assert row["_provider"] == "C" and row["borrowers"] == "A, B"
    assert row["covered_minor"] == 10 * million
    assert (
        row["contractual_minor"]
        == row["recognized_minor"]
        == row["residual_minor"]
        == 5 * million
    )
    data["cap_events"] = [
        {
            "cap_id": "shared",
            "event": "paid",
            "action": "payment",
            "valid_from": DAY,
            "recorded": DAY,
            "amount": million,
        }
    ]
    assert answer()["recognized_minor"] == 4 * million
    data["roles_on_contract"][0]["role"] = "borrower"
    assert answer()["contractual_minor"] is None
    with pytest.raises(ValueError):
        plan("groups", subjects=["C"], subject_scope="provider")


def test_company_question_never_substitutes_parent():
    from demo.analyst import check_meaning, company_source

    question = (
        "What is the legal name and country of registration of the selected company?"
    )
    fields = {"name": "$name", "country": "$country"}
    assert company_source(question) == "parties"
    check_meaning(question, plan("parties", subjects=["C"], select=fields))
    with pytest.raises(ValueError, match="legal party"):
        check_meaning(question, plan("groups", subjects=["C"], select=fields))
    with pytest.raises(ValueError, match="legal party"):
        check_meaning(
            question,
            plan(
                "parties", subjects=["C"], select=fields, subject_scope="group_members"
            ),
        )


def test_missing_posting_account_is_a_publication_error():
    from scripts.h16_cases import observations
    from scripts.h16_publish import verify

    with pytest.raises(ValueError, match="posting references missing account"):
        verify(observations("P2", "substitution"))


def test_local_group_questions_use_only_authorized_columns():
    import asyncio
    import json

    from demo.credit_questions import group_request

    async def sorted_rows(messages, *, schema):
        assert "ascending group IDs" in schema["properties"]["choice"]["enum"]
        return '{"choice":"ascending group IDs"}'

    fields = {"fields": ["party", "gross_usd", "undrawn_usd"]}
    question = "List worldwide group identifiers, gross and undrawn USD in ascending order of group ID."
    action = json.loads(asyncio.run(group_request(question, fields, sorted_rows)))
    p = action["arguments"]["plan"]
    assert p["select"] == {
        "party": "$party",
        "gross_usd": "$gross_usd",
        "undrawn_usd": "$undrawn_usd",
    }
    assert p["order"] == ["party"]
    unsupported = asyncio.run(
        group_request(
            "Show the group gross exposure and approved limit.", fields, sorted_rows
        )
    )
    assert json.loads(unsupported)["operation"] == "clarify"


def test_local_summary_uses_only_the_discovered_filter_and_measure():
    import asyncio
    import json

    from demo.credit_questions import group_request
    from hc16.vocabulary import aggregate_contract

    async def choose(messages, *, schema):
        assert "region 150 Europe" in schema["properties"]["choice"]["enum"]
        return '{"choice":"region 150 Europe"}'

    data = {"aggregate_contract": aggregate_contract(DAY)}
    action = json.loads(
        asyncio.run(
            group_request(
                "Show total gross exposure for European groups.", data, choose
            )
        )
    )
    assert action["arguments"]["plan"] == {
        "source": "groups",
        "select": {"gross": "$gross_usd"},
        "where": ["eq", "$region", "150"],
        "measures": {"gross": ["sum", "gross"]},
    }


def test_portfolio_onboarding_keeps_source_contracts_and_history():
    from hc16.contract import DIRS
    from scripts.credit_bank import originate
    from scripts.credit_data import contracts

    old = contracts(0, 10, 1616, "corporate")
    new = originate(0, 10, 1616, "corporate")
    for t in (
        "parties",
        "accounts",
        "lines",
        "postings",
        "statements",
        "trades",
        "marks",
        "sureties",
    ):
        assert old[t] == new[t]
    regs = {r[4] for r in new["parties"]}
    for table in DIRS.values():
        assert [r[0] for r in old[table]] == [r[0] for r in new[table]]
        assert all(r[3] in regs for r in new[table])
    assert any(not r[3] for t in DIRS.values() for r in old[t])


def test_portfolio_limits_precede_acquisitions_and_market_movements():
    from scripts.credit_bank import underwrite
    from scripts.credit_data import contracts

    r = contracts(0, 35, 1616, "corporate", bank=True)
    assert any(e[0].startswith("Acq") for e in r["edges"])
    historical = {
        **r,
        "edges": [e for e in r["edges"] if not e[0].startswith("Acq")],
        "marks": [],
        "postings": [],
        "statements": [],
    }
    underwrite(r, 1616)
    underwrite(historical, 1616)
    assert historical["limits"] == r["limits"]
    assert any(x[4] > 90_000_000 for x in r["limits"])
    assert len({x[2] for x in r["ratings"]}) == 6


def test_portfolio_rates_and_limits_are_reproducible():
    from scripts.credit_bank import originate, rates

    assert originate(0, 4, 89, "corporate") == originate(0, 4, 89, "corporate")
    assert list(rates(89)) == list(rates(89))
    for currency, _, _, _, value, *_ in rates(89):
        if currency == "HKD":
            assert 1274 <= value <= 1290
        if currency == "USD":
            assert value == 10000
