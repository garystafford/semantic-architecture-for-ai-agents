"""Functional contracts for the separate Harbor Credit 2.0 bank."""

from types import SimpleNamespace

import pytest
from rdflib import Graph, URIRef
from rdflib.namespace import RDFS

from harbor import credit_catalog as catalog
from harbor.credit import rows_at, verify_paths
from harbor.credit_rules import (
    allocate,
    bank_amounts,
    capacity,
    decide,
    model_result,
    outstanding_cap,
    recognize,
)
from harbor.planner import Plan
from harbor.service import Denied, Service
from scripts.credit_data import extend
from scripts.generate_sources import build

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
    assert decide(dict(limit, waiver_until=DAY), 110, DAY) == (10, "review")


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
    from harbor.credit_rules import portfolio_result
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
    from harbor.service import displayed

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

    from harbor.credit import protection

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
    from scripts.scenario_cases import observations
    from scripts.publish_graph import verify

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
    from harbor.vocabulary import aggregate_contract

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
    from harbor.contract import DIRS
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

    # A curated legal name must reach every directory without shifting the
    # seeded identifiers, ownership, transactions or limits of any company.
    previous = originate(137, 1, 1616, "corporate", release="h16v5port")
    current = originate(137, 1, 1616, "corporate")
    party = next(r for r in current["parties"] if r[0] == "Pd1467948e616a26f")
    assert party[1:3] == ("Bennett Motor Group Ltd", "Bennett Motor Group|Bennett")
    prior_party = next(r for r in previous["parties"] if r[0] == party[0])
    assert prior_party[1] != party[1] and prior_party[2] != party[2]
    assert current.keys() == previous.keys()
    for table, rows in previous.items():
        if table == "parties":
            expected = [
                (r[0], *party[1:3], *r[3:]) if r[0] == party[0] else r for r in rows
            ]
        elif table in DIRS.values():
            assert any(r[3] == party[4] for r in rows)
            expected = [
                (r[0], party[1], *r[2:]) if r[3] == party[4] else r for r in rows
            ]
        else:
            expected = rows
        assert current[table] == expected, table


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


def test_bank_report_valuation_and_knowledge_dates_are_separate():
    from demo.banking_reports import bind

    p = bind(
        "Trade marks by valuation date",
        "Marks on November 30 and December 31, 2025 restated as known by January 31, 2026",
        "2025-12-31",
        ["deal"],
    )
    assert p["known_at"] == "2026-01-31"
    assert p["where"] == [
        "or",
        ["eq", "$valued", "2025-11-30"],
        ["eq", "$valued", "2025-12-31"],
    ]
    assert (
        bind(
            "Trade marks by valuation date",
            "Marks on November 31, 2025",
            "2025-12-31",
            [],
        )
        is None
    )


def test_bank_report_ledger_intent_must_match_the_user():
    import asyncio
    import json

    from demo.banking_reports import prepare

    async def interpret(**intent):
        async def model(messages, *, schema):
            assert schema["required"] == ["account", "entry", "attribute"]
            return json.dumps(intent)

        return await prepare(
            "Show recorded purpose for entry 123 of account ACC7 booked in April 2026",
            "2026-04-30",
            ["person"],
            {"sources": ["postings"], "operations": []},
            model,
            None,
            "sample",
        )

    expected = {"account": "ACC7", "entry": 123, "attribute": "purpose"}
    p = asyncio.run(interpret(**expected))
    assert p["select"]["purpose"] == "$purpose" and "counterparty" not in p["select"]
    assert p["where"] == ["and", ["eq", "$account", "ACC7"], ["eq", "$seq", 123]]
    for changed in (
        {"attribute": "counterparty"},
        {"account": "ACC"},
        {"entry": 12},
    ):
        assert asyncio.run(interpret(**(expected | changed))) is None


def test_bank_report_direct_children_and_ultimate_group_differ():
    from demo.banking_reports import bind

    t = "Every direct subsidiary has guarantees"
    q = "Is there at least one direct subsidiary and does every direct subsidiary have an obligation?"
    p = bind(t, q, "2025-12-31", ["A"])
    assert p["source"] == "parties"
    assert p["select"]["flag"][:2] == ["and", ["any", "children", "s", True]]
    assert (
        bind(
            t,
            "Does every direct subsidiary of the group have obligations?",
            "2025-12-31",
            ["A"],
        )["source"]
        == "groups"
    )


def test_bank_report_follows_same_descendant_for_both_conditions():
    from demo.banking_reports import bind

    p = bind(
        "Guarantees by controlled descendants registered in a country",
        "Which controlled descendants registered in Japan guarantee a loan?",
        "2025-12-31",
        ["X"],
    )
    assert p["select"]["flag"] == [
        "any",
        "descendants",
        "s",
        ["and", ["eq", "$s.country", "JP"], ["any", "s.sureties", "g", True]],
    ]


def test_bank_report_does_not_replace_advanced_analysis():
    from demo.banking_reports import supports

    assert not supports("Which group has the highest drawn exposure?")
    assert not supports("Which trading portfolios have offsetting trades?")
    assert not supports("Show available credit for each facility.")
    assert not supports("Did an acquisition create a breach?")
    assert supports("List active facilities with maturity dates.")


def test_bank_report_maturity_bounds():
    from demo.banking_reports import bind

    title = "Active facilities and maturities"
    assert bind(title, "List facilities maturing after close", "2025-12-31", []) is None
    p = bind(
        title,
        "List facilities maturing strictly after close through February 28, 2026 inclusive",
        "2025-12-31",
        [],
    )
    assert p["where"] == [
        "and",
        ["gt", "$maturity", "2025-12-31"],
        ["le", "$maturity", "2026-02-28"],
    ]


def test_bank_report_does_not_guess_missing_alias():
    import asyncio

    from demo.banking_reports import prepare

    class Directory:
        async def call(self, op, **args):
            assert op == "find" and args["q"] == "Wide Harbor"
            return {"rows": [{"id": "A"}, {"id": "B"}]}

    async def model(messages, *, schema):
        return '{"report":"legal"}'

    result = asyncio.run(
        prepare(
            "What is the legal name for the alias Wide Harbor?",
            "2025-12-31",
            [],
            {"sources": ["parties"], "operations": []},
            model,
            Directory(),
            "sample",
        )
    )
    assert "Several records" in result["clarification"] and "subjects" not in result


def test_native_inventory_detects_same_total_different_transactions():
    from harbor.native import fingerprint, verify_inventory

    issued = fingerprint([("a", 200), ("b", 300)])
    verify_inventory("postings", fingerprint([("b", 300), ("a", 200)]), issued)
    with pytest.raises(ValueError, match="source inventory mismatch postings"):
        verify_inventory("postings", fingerprint([("a", 250), ("b", 250)]), issued)


def test_bank_report_preserves_posting_basis_and_month():
    from demo.banking_reports import bind

    p = bind(
        "Signed ledger postings",
        "Show April 2026 postings by value date",
        "2026-04-30",
        [],
    )
    assert p["since"] == "2026-04-01" and p["date_basis"] == "value"
    assert (
        bind("Signed ledger postings", "Show April 2026 postings", "2026-05-31", [])
        is None
    )


def test_credit2_launcher_isolates_local_validation(tmp_path):
    import os
    import shutil
    import subprocess
    from pathlib import Path

    launcher = tmp_path / "deployment" / "credit2"
    launcher.parent.mkdir()
    shutil.copy(Path(__file__).parents[1] / "deployment" / "credit2", launcher)
    docker = tmp_path / "docker"
    docker.write_text(
        '#!/bin/sh\necho "$HC16_PROVIDER $HC16_PAID_ENABLED $ANALYST_PORT '
        '${OPENAI_API_KEY:+has-key} $*"\n'
    )
    docker.chmod(0o700)
    env = dict(
        os.environ,
        PATH=str(tmp_path) + os.pathsep + os.environ["PATH"],
        HC16_HOME=str(tmp_path),
        OPENAI_API_KEY="fixture",
        ESI_OPENAI_ENV_FILE="/private/fixture",
        HC16_PROVIDER="local",
    )
    env.pop("HC16_PAID_ENABLED", None)

    def launch(*args):
        return subprocess.check_output([launcher, *args], env=env, text=True).strip()

    normal = launch()
    assert normal.startswith("openai 1 8898 has-key compose")
    assert "-p application -f compose.application.yaml" in normal
    assert "up -d --build --wait" in normal
    local = launch("--validate-local")
    assert local.startswith("ollama-validation 0 8899  compose")
    assert "-p application-validation " in local
    assert "analyst-key.yaml" not in local
    env["HC16_PAID_ENABLED"] = "0"
    assert launch().startswith("openai 0 8898  compose")
    env.pop("OPENAI_API_KEY")
    env["HC16_PAID_ENABLED"] = "1"
    assert "analyst-key.yaml" in launch()
    env.pop("ESI_OPENAI_ENV_FILE")
    assert "analyst-key.yaml" not in launch()
    (tmp_path / "analyst-openai.env").write_text("OPENAI_API_KEY=fixture")
    assert "analyst-key.yaml" in launch()
    assert "analyst-key.yaml" not in launch("--validate-local")
    env["HC16_PAID_ENABLED"] = "0"
    assert "analyst-key.yaml" not in launch()
    with pytest.raises(subprocess.CalledProcessError):
        launch("--validate-locally")


def test_credit2_configured_model_plans_banking_reports(monkeypatch):
    import asyncio
    import json

    import httpx
    import openai

    from demo import analyst

    monkeypatch.delenv("HC16_PROVIDER", raising=False)
    monkeypatch.delenv("HC16_OPENAI_MODEL", raising=False)
    monkeypatch.delenv("HC16_REASONING_EFFORT", raising=False)
    monkeypatch.setenv("HC16_PAID_ENABLED", "1")
    monkeypatch.setenv("OPENAI_API_KEY", "fixture")
    monkeypatch.setenv("OPENAI_BASE_URL", "http://localhost:11434")
    calls = []

    def respond(request):
        assert str(request.url) == "https://api.openai.com/v1/responses"
        calls.append(json.loads(request.content))
        return httpx.Response(
            200,
            json={
                "id": "resp_test",
                "object": "response",
                "status": "completed",
                "model": calls[-1]["model"],
                "output": [
                    {
                        "type": "message",
                        "role": "assistant",
                        "content": [
                            {
                                "type": "output_text",
                                "text": '{"report":"effective"}',
                                "annotations": [],
                            }
                        ],
                    }
                ],
            },
        )

    sdk = openai.AsyncOpenAI
    monkeypatch.setattr(
        openai,
        "AsyncOpenAI",
        lambda **kw: sdk(
            **kw, http_client=httpx.AsyncClient(transport=httpx.MockTransport(respond))
        ),
    )

    class Bank:
        async def call(self, op, **kwargs):
            if op == "discover":
                return {
                    "releases": ["h16v5port"],
                    "months": ["2025-12-31"],
                    "sources": ["parties"],
                    "operations": ["query"],
                    "credit_releases": ["h16v5port"],
                }
            assert op == "query" and kwargs["plan"]["source"] == "parties"
            return {"ticket": "submitted"}

    result, raw = asyncio.run(
        analyst.ask(
            Bank(),
            "What is this company’s effective credit grade, investment grade band and any reason a grade is unavailable?",
            "h16v5port",
            "2025-12-31",
            subjects=["P0b04f4efe3de86e2"],
        )
    )
    assert result["ticket"] == "submitted" and len(raw) == 1
    (action,) = calls
    assert action["model"] == "gpt-6.2-sol" and action["reasoning"] == {
        "effort": "medium"
    }
    assert action["store"] is False
    fmt = action["text"]["format"]
    assert fmt["type"] == "json_schema" and fmt["strict"]
    assert "effective" in fmt["schema"]["properties"]["report"]["enum"]

    monkeypatch.setenv("HC16_OPENAI_MODEL", "test-structured-model")
    monkeypatch.setenv("HC16_OLLAMA_MODEL", "local-only")
    asyncio.run(analyst.generate(action["input"], schema=fmt["schema"]))
    assert calls[-1]["model"] == "test-structured-model"
    assert "reasoning" not in calls[-1]
    assert calls[-1]["text"] == action["text"]
    monkeypatch.setenv("HC16_REASONING_EFFORT", "low")
    asyncio.run(analyst.generate(action["input"]))
    assert calls[-1]["reasoning"] == {"effort": "low"}
    monkeypatch.setenv("HC16_OPENAI_MODEL", "  ")
    with pytest.raises(ValueError, match="Model unavailable"):
        asyncio.run(analyst.generate([]))
    assert len(calls) == 3


def test_credit2_missing_key_and_validation_guard(monkeypatch, tmp_path):
    import asyncio
    import json

    from fastapi.testclient import TestClient

    from demo import analyst

    monkeypatch.setenv("HC16_PROVIDER", "openai")
    monkeypatch.setenv("HC16_OPENAI_MODEL", "audit-model")
    monkeypatch.setenv("HC16_REASONING_EFFORT", "")
    monkeypatch.delenv("HC16_OLLAMA_MODEL", raising=False)
    monkeypatch.setenv("HC16_PAID_ENABLED", "1")
    monkeypatch.setattr(analyst, "api_key", lambda: None)
    monkeypatch.setattr(analyst, "Client", lambda *args: SimpleNamespace(trace=[]))
    url = "http://127.0.0.1:8898"
    with TestClient(
        analyst.app_for("combined", 8898, audit_path=tmp_path), base_url=url
    ) as client:
        html = client.get("/").text
        assert (
            "OpenAI" in html
            and "GPT-6.2 Sol" not in html
            and "audit-model" not in html
            and 'id="ask" disabled' in html
            and "API key required" in html
        )
        result = client.post(
            "/call",
            headers={"Origin": url},
            json={"channel": "REST", "op": "ask", "session": "test", "args": {}},
        )
        assert "AI unavailable" in result.json()["error"]
        receipt = json.loads(next(tmp_path.glob("*.json")).read_text())
        assert (
            receipt["model_config"]["id"] == "audit-model"
            and receipt["model_config"]["effort"] is None
            and not receipt["raw_model_outputs"]
        )
        monkeypatch.setenv("HC16_PROVIDER", "ollama-validation")
        with pytest.raises(ValueError, match="Model unavailable"):
            asyncio.run(analyst.generate([]))
        monkeypatch.setenv("HC16_PAID_ENABLED", "0")
        html = client.get("/").text
        assert (
            "Local validation only · Ollama" in html and 'id="ask" disabled' not in html
        )
        assert analyst.model_config()["id"] == "qwen3:4b"
        monkeypatch.setenv("HC16_OLLAMA_MODEL", "local-test:small")
        assert analyst.model_config()["id"] == "local-test:small"
        monkeypatch.setenv("HC16_PROVIDER", "local")
        assert not analyst.model_config()["enabled"]
