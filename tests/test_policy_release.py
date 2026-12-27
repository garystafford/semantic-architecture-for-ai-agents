"""Acceptance gates for immutable Harbor policy releases."""

import copy
import json
from types import SimpleNamespace

import pytest
from rdflib import Graph, URIRef

from harbor import credit_catalog as catalog
from harbor.contract import MONTHS, dateplus
from harbor.credit import groups, joint_claims, portfolios
from harbor.credit_rules import decide
from harbor.edition import (
    BINDINGS,
    POLICY,
    REFERENCE,
    dated,
    percent,
    reporting_policy,
    unique,
    validate_policy,
)
from harbor.semantics import balances, grade

DAY = "2025-12-31"


@pytest.mark.parametrize("close", MONTHS)
def test_policy_for_original_and_restated_closes(close):
    assert dated(close, close) == dated(close, "2026-02-02")
    with pytest.raises(ValueError):
        dated(close, "2024-11-01")


@pytest.mark.parametrize(
    "issue",
    [
        "role",
        "path",
        "approval",
        "units",
        "scope",
        "operator",
        "limit",
        "credit",
        "scale",
        "eligibility",
        "mixed",
        "calendar",
        "order",
        "unauthorized",
        "time",
    ],
)
def test_invalid_publication_refused(issue):
    p, b, r = map(copy.deepcopy, (POLICY, BINDINGS, REFERENCE))
    if issue == "role":
        del b["roles"]["joint"]
    if issue == "path":
        del b["paths"]["liabilities"]
    if issue == "approval":
        p["approval"] = "draft"
    if issue == "units":
        p["measures"]["balances"]["unit"] = "euro cents"
    if issue == "scope":
        p["attribution"] = "guess"
    if issue == "operator":
        p["conditions"]["run"][0][1] = "exec"
    if issue == "limit":
        p["limit"]["basis"]["commitment"] = "unknown"
    if issue == "credit":
        del p["measures"]["credit_obligations"]
    if issue == "scale":
        p["currency"]["scale"] = 100
    if issue == "eligibility":
        p["conditions"]["run"][0][1] = "ge"
    if issue == "mixed":
        r["editions"].append(r["editions"][-1])
    if issue == "calendar":
        p["until"] = "2025-11-30"
    if issue == "order":
        p["protection"]["order"].reverse()
    if issue == "unauthorized":
        b["views"]["asset_claims"] += " tax_id"
    if issue == "time":
        p["recorded"] = "2026-12-31"
    with pytest.raises(ValueError):
        validate_policy(p, b, r)


def test_no_duplicate_policy_key():
    with pytest.raises(ValueError):
        json.loads(
            '{"approval":"draft","approval":"approved"}', object_pairs_hook=unique
        )


def test_missing_ontology_role(monkeypatch):
    monkeypatch.setitem(
        catalog.KNOWLEDGE,
        "bank.ttl",
        catalog.KNOWLEDGE["bank.ttl"].replace("hasPrimaryBorrower", "missing"),
    )
    with pytest.raises(ValueError, match="role"):
        catalog.definitions(Graph())


def test_public_graph_definitions_and_pinned_binding():
    g = Graph()
    catalog.definitions(g)
    assert not any(str(s).endswith("securedBy") for s in g.subjects())
    assert len(set(g.subjects(URIRef(catalog.BASE + "formula"), None))) == len(
        POLICY["measures"]
    )
    assert "tax_id" not in g.serialize(format="turtle")
    terms = catalog.policy_terms()
    terms["binding"] = "wrong"
    with pytest.raises(ValueError, match="edition"):
        catalog.read_policy(
            SimpleNamespace(
                run=lambda _: [
                    (catalog.BASE + "policy", catalog.BASE + k, v)
                    for k, v in terms.items()
                ]
            )
        )


def test_borrower_switch_dedup_and_legacy_isolation(monkeypatch):
    line = {
        "_key": ("lines", "A"),
        "facility": "A",
        "commitment_usd": 100,
        "drawn_usd": 20,
        "undrawn_usd": 80,
    }
    co = dict(line, _key=("lines", "B"), facility="B", drawn_usd=40, undrawn_usd=60)
    roles = {"primary": [line], "joint": [co, co, line]}
    assert balances(roles, False)["utilization_pct"] == 20
    monkeypatch.setitem(POLICY, "attribution", "liable")
    assert balances(roles, False)["utilization_pct"] == 30
    assert balances(roles, True)["utilization_pct"] is None
    with reporting_policy(False):
        assert balances(roles, False)["utilization_pct"] == 20
    assert balances(roles, False)["utilization_pct"] == 30
    assert percent(0, 0) is None and percent(0, 3) == 0 and percent(1, 32) == 3.13


def test_unsupported_liability_fails_closed():
    o = {
        "obligation": "x",
        "facility": "f",
        "liability": "proportional",
        "borrower_id": "a",
    }
    data = {
        "obligations": [o],
        "liabilities": [dict(o, basis="proportional", borrower_id=x) for x in "ab"],
    }
    with pytest.raises(ValueError, match="shares"):
        joint_claims(data, catalog.policy_terms())


def test_missing_set_blocks_portfolio():
    data = {
        "trade_terms": [],
        "trades": [{"trade": "T"}],
        "trade_register": [
            {
                "instrument": "T",
                "state": "active",
                "start": "2025-01-01",
                "end": DAY,
                "early": "",
            }
        ],
    }
    with pytest.raises(ValueError, match="population"):
        list(portfolios(data, {}, DAY, {}))


def test_rating_at_changed_boundary(monkeypatch):
    r = {
        "review": "A",
        "effective": dateplus(DAY, -30),
        "grade": "A",
        "scale": "HC-6-v1",
        "recorded": DAY,
        "replaces": "",
        "state": "active",
    }
    monkeypatch.setitem(POLICY["rating"], "days", 30)
    assert grade([r], [], DAY, DAY, "company") == ("A", None)
    r["effective"] = dateplus(DAY, -31)
    assert grade([r], [], DAY, DAY, "company") == (None, "stale")


def test_contractual_and_retained_limit_and_waiver():
    limit = {
        "decision_id": "L",
        "scope_id": "S",
        "basis": "commitment",
        "currency": "USD",
        "cap": 70,
        "authority": "Credit",
        "parent_limit": "",
        "waiver_until": "",
    }
    member = {
        "scope_id": "S",
        "mode": "control",
        "membership": "M",
        "subject_id": "A",
        "member_id": "A",
        "authority": "Credit",
        "decision": "approved",
        "review_due": DAY,
    }
    data = {
        "perimeters": [member],
        "credit_limits": [limit],
        "fx": [
            {
                "quote": "USD",
                "valued": DAY,
                "rate_type": "close",
                "currency": "USD",
                "rate": 10000,
            }
        ],
        "edges": [],
    }
    lines = {
        "F": {
            "facility": "F",
            "_parties": {"A"},
            "currency": "USD",
            "bank_share_minor": 100,
            "retained_minor": 60,
        }
    }

    def result():
        return next(
            groups(
                data,
                {("subjects", "A"): "A"},
                DAY,
                DAY,
                lines,
                {"A": {"legal_name": "Firm", "ownership_issue": None}},
                {"A": set()},
                set(),
                None,
                catalog.policy_terms(),
            )
        )

    assert result()["status"] == "breach"
    assert decide(dict(limit, waiver_until=DAY), 100, DAY) == (30, "review")
    limit["basis"] = "retained"
    assert result()["status"] == "within limit"
    limit["basis"] = "unapproved"
    assert result()["observed_minor"] is None


def test_shapes_block_unsourced_measures_and_private_graph_data():
    from rdflib import RDF, Literal

    from scripts.credit_shapes import validate_definitions

    graph = Graph()
    catalog.definitions(graph)
    validate_definitions(graph)
    invalid = (
        URIRef(catalog.BASE + "Party/private"),
        RDF.type,
        URIRef(catalog.BASE + "Party"),
    )
    graph.add(invalid)
    with pytest.raises(ValueError, match="private"):
        validate_definitions(graph)
    graph.remove(invalid)
    graph.add(
        (
            URIRef(catalog.BASE + "measure.gross"),
            URIRef(catalog.BASE + "unit"),
            Literal("EUR"),
        )
    )
    with pytest.raises(ValueError, match="business definitions"):
        validate_definitions(graph)


def test_legacy_scenario_isolation(monkeypatch):
    from harbor.service import scenario

    monkeypatch.setitem(POLICY["currency"], "rounding", "half-even")
    row = {"scope": "group", "gross_usd": 100, "undrawn_usd": 5, "limit_usd": 120}
    assert scenario(row, 10, False)["reduction_usd"] == 0
    assert scenario(dict(row, _credit=False), 10, False)["reduction_usd"] == 1


def test_publication_can_tighten_opinion_expiry(monkeypatch):
    from harbor.edition import qualifies

    data = {"expires": DAY, "jurisdiction": "home", "basis": "principal"}
    inputs = {"day": DAY, "component": "principal", "jurisdiction": "home"}
    assert qualifies("legal", data, **inputs)
    changed = copy.deepcopy(POLICY["conditions"])
    changed["legal"][0][1] = "gt"
    monkeypatch.setitem(POLICY, "conditions", changed)
    validate_policy(POLICY, BINDINGS, REFERENCE)
    assert not qualifies("legal", data, **inputs)
