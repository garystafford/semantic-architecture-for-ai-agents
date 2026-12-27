"""Regressions for the semantic service, planner and interface lifecycle."""

import asyncio
import hashlib
import json
import threading

import pytest
from tests.test_harbor_contrasts import D, project

from demo.analyst import ask, check_meaning
from harbor.contract import canonical
from harbor.planner import Evaluation, Plan, summary_plan
from harbor.service import Denied, Service
from harbor.vocabulary import aggregate_contract, code


def plan(source="groups", **kw):
    return Plan(source=source, release="h16test", as_of=D, interpretation="test", **kw)


def same_party(field, relation, condition=True):
    return [
        "any",
        "descendants",
        "unit",
        [
            "and",
            ["eq", "$unit." + field, "CA"],
            ["any", "unit." + relation, "link", condition],
        ],
    ]


@pytest.mark.parametrize(
    "variant,want",
    [
        ("same_sibling", True),
        ("different_sibling", False),
        ("grandchild", True),
        ("no_children", False),
        ("unknown", None),
    ],
)
def test_descendant_requires_same_party(variant, want):
    w = project("G3", variant)
    expr = same_party("country", "sureties")
    p = plan(select={"exists": expr})
    check_meaning("Is a subsidiary registered in Canada the obligor on a guarantee?", p)
    assert Evaluation(w).value(expr, w.byid["groups", "P"]) is want


@pytest.mark.parametrize("op", ["eq", "ne", "lt", "in"])
def test_cross_domain_join_rejected(op):
    with pytest.raises(ValueError, match="Different identifier"):
        plan(
            select={
                "exists": same_party(
                    "country", "sureties", [op, "$link.obligor", "$unit.party"]
                )
            }
        )
    plan(
        select={
            "exists": same_party(
                "country", "sureties", [op, "$link.owner", "$unit.party"]
            )
        }
    )


def test_meaning_and_counterexamples():
    with pytest.raises(ValueError, match="co-borrowed"):
        check_meaning(
            "Any guarantee obligations?",
            plan(select={"exists": ["any", "obligations", "j", True]}),
        )
    check_meaning(
        "Any co-borrower obligations?",
        plan(select={"exists": ["any", "obligations", "j", True]}),
    )
    raw = plan("parties", select={"area": "$jurisdiction"})
    with pytest.raises(ValueError, match="registration"):
        check_meaning("Show registered countries", raw)
    check_meaning("Show the raw directory registration jurisdiction", raw)
    partial = plan(select={"amount": "$known_usd"})
    with pytest.raises(ValueError, match="gross_usd"):
        check_meaning("Certify gross commitments", partial)
    check_meaning("What is the known subtotal of gross?", partial)


@pytest.mark.parametrize(
    "variant,reason", [("cycle", "cycle"), ("conflicting_roots", "multiple ultimate")]
)
def test_control_reason_without_losing_local_exposure(variant, reason):
    w = project("G2", variant)
    a = w.people["A"]
    assert (
        a["root"] is None
        and reason in a["ownership_issue"]
        and reason in a["attribution_issue"]
    )
    assert a["gross_usd"] == 1000
    if variant == "cycle":
        assert "cycle" in w.people["B"]["attribution_issue"]


def test_missing_shares():
    w = project("R2", "missing_shares")
    holders = [r for (t, _), r in w.byid.items() if t == "holders"]
    assert holders and any(r["share_bp"] is None for r in holders)
    assert all(r["allocated_balance"] is None and r["share_bp"] != -1 for r in holders)


class Runtime:
    version = "test"

    def check(self):
        pass

    def domain(self, name):
        return "cases"

    def __init__(self):
        self.meta = {"releases": {"h16test": {}}}
        self.running = threading.Event()
        self.resume = threading.Event()

    def run(self, p, progress):
        progress(0, 1)
        self.running.set()
        assert self.resume.wait(5)
        progress(1, 1)
        return {"rows": [{"some": 2}], "summary": {"status": "complete"}}


@pytest.fixture
def svc(tmp_path):
    service = Service(Runtime(), tmp_path, tmp_path)
    (tmp_path / "grants.json").write_text(
        canonical(
            {
                hashlib.sha256(role.encode()).hexdigest(): role
                for role in ["aggregate", "analyst"]
            }
        )
    )
    yield service
    service.rt.resume.set()
    service.shutdown.set()
    service.pool.shutdown(wait=True)


def headers(role):
    return {"authorization": "Bearer " + role, "x-interaction": "abcdefgh12345678"}


@pytest.mark.parametrize("channel", ["REST", "MCP"])
@pytest.mark.parametrize("finish", [True, False])
def test_cancellation_linearization(svc, channel, finish):
    def call(op, **args):
        return svc.call(headers("analyst"), op, args, channel)

    ticket = call(
        "query",
        plan=plan(select={"some": "$gross_usd"}).model_dump(),
        idempotency_key="abc",
    )["ticket"]
    assert svc.rt.running.wait(5)
    if finish:
        svc.rt.resume.set()
        svc.pool.shutdown(wait=True)
    expect = "completed" if finish else "cancelled"
    assert call("cancel", ticket=ticket) == {"state": expect}
    svc.rt.resume.set()
    svc.pool.shutdown(wait=True)
    assert call("cancel", ticket=ticket) == {"state": expect}
    assert call("status", ticket=ticket)["state"] == expect
    if finish:
        assert call("page", ticket=ticket)["rows"] == [{"some": 2}]
    else:
        with pytest.raises(ValueError):
            call("page", ticket=ticket)
    with pytest.raises(Denied):
        svc.call(
            dict(headers("analyst"), **{"x-interaction": "bbbbbbbbbbbbbbbb"}),
            "cancel",
            {"ticket": ticket},
            channel,
        )


def summary(**kw):
    return plan(
        **dict(
            {
                "select": {"exposure": "$gross_usd"},
                "measures": {"amount": ["sum", "exposure"]},
            },
            **kw,
        )
    )


@pytest.mark.parametrize(
    "field,value,expected",
    [
        ("country", "Germany", "DE"),
        ("country", "Brazil", "BR"),
        ("country", "Japan", "JP"),
        ("region", "Europe", "150"),
        ("region", 9, "009"),
        ("activity", 28, "28"),
        ("band", "Below investment grade", "below"),
    ],
)
def test_summary_shape(svc, field, value, expected):
    p = summary_plan(summary(where=["eq", "$" + field, value]))
    svc.policy(p, "aggregate")
    assert p.where == ["eq", "$" + field, expected] and p.measures == {
        "gross": ["sum", "gross"]
    }
    assert summary_plan(p) == p


def test_catalog_scope_and_date(svc):
    d = svc.call(
        headers("aggregate"), "discover", {"source": "groups", "as_of": D}, "REST"
    )
    assert d["aggregate_contract"] == aggregate_contract(D)
    assert (
        not d.get("key")
        and not d["relations"]
        and not d["relationship_meanings"]
        and set(d["definitions"]) <= set(d["fields"])
    )
    with pytest.raises(ValueError):
        code("activity", 11, "2024-12-31")
    assert code("activity", 11, D) == "11"
    for value in ["invalid", "$owner", True, None, ["eq", "a", "a"]]:
        with pytest.raises(ValueError):
            code("country", value, D)


@pytest.mark.parametrize(
    "kw",
    [
        {"subjects": ["X"]},
        {"where": ["eq", "$country", "$region"]},
        {"where": ["eq", "$name", "A"]},
        {"select": {"exposure": "$known_usd"}},
        {"select": {"exposure": "$gross_usd", "name": "$name"}},
        {"measures": {"amount": ["max", "exposure"]}},
        {"order": ["amount"]},
        {"where": ["or", True, True]},
    ],
)
def test_no_policy_expansion(svc, kw):
    with pytest.raises(Denied):
        svc.policy(summary_plan(summary(**kw)), "aggregate")


def test_host_repair_without_disclosing_an_answer():
    class Client:
        async def call(self, op, **args):
            if op == "query":
                assert "sureties" in canonical(
                    args["plan"]
                ) and "obligations" not in canonical(args["plan"]["select"])
                return {"ticket": "only-valid-plan"}
            if args:
                return {
                    "fields": ["party"],
                    "relations": {"sureties": "sureties"},
                    "relationship_meanings": {"sureties": "guarantees"},
                }
            return {
                "releases": ["h16test"],
                "months": [D],
                "sources": ["groups"],
                "operations": ["query"],
                "populations": {"h16test": "corporate"},
            }

    async def generate(messages):
        assert (
            "corporate" in messages[1]["content"]
            and "guarantees" in messages[1]["content"]
        )
        rel = "obligations" if len(messages) == 2 else "sureties"
        return json.dumps(
            {
                "operation": "query",
                "arguments": {
                    "plan": {
                        "source": "groups",
                        "select": {"flag": ["any", rel, "g", True]},
                    }
                },
            }
        )

    result, attempts = asyncio.run(
        ask(
            Client(),
            "Are there guarantee obligations?",
            "h16test",
            D,
            generate_fn=generate,
        )
    )
    assert len(attempts) == 2 and result["ticket"] == "only-valid-plan"


@pytest.mark.parametrize(
    "expr",
    [
        ["coalesce", "$link.obligor", ""],
        ["if", True, "$link.obligor", ""],
        ["first", "unit.sureties", "other", "$other.obligor"],
    ],
)
def test_identifiers_nested(expr):
    with pytest.raises(ValueError, match="Different identifier"):
        plan(
            select={
                "ok": same_party("country", "sureties", ["eq", expr, "$unit.party"])
            }
        )


def test_approved_predicates_at_correct_grain():
    p = plan(
        where=["in", "$region", "Asia", "Europe", 2],
        select={"test": same_party("country", "sureties")},
    )
    assert p.where == ["in", "$region", "142", "150", "002"]
    p = plan(where=["any", "members", "s", ["eq", "Japan", "$s.country"]])
    assert p.where[3] == ["eq", "JP", "$s.country"]
    assert plan(where=["eq", "$activity", 62]).where[2] == "62"
    assert plan(where=["eq", "$jurisdiction", "france"]).where[2] == "france"
    with pytest.raises(ValueError, match="Unknown"):
        plan(where=["eq", "$region", "Atlantis"])


def test_two_witnesses_cannot_prove_one():
    split = [
        "and",
        ["any", "descendants", "s", ["eq", "$s.country", "Canada"]],
        ["any", "descendants", "s", ["any", "s.sureties", "g", True]],
    ]
    p = plan(select={"ok": split})
    with pytest.raises(ValueError, match="single any"):
        check_meaning(
            "Is the same subsidiary registered in Canada and an obligor on a guarantee?",
            p,
        )
    check_meaning(
        "Is one subsidiary registered in Canada and another an obligor on a guarantee?",
        p,
    )


def test_direct_subsidiary_and_any_depth_are_distinct():
    child = same_party("country", "sureties")
    child[1] = "children"
    direct = plan(select={"match": child})
    transitive = plan(select={"match": same_party("country", "sureties")})
    q = "Is a direct subsidiary both registered in Canada and an obligor on a guarantee?"
    check_meaning(q, direct)
    with pytest.raises(ValueError, match="single any"):
        check_meaning(q, transitive)
    all_depths = q.replace("direct subsidiary", "direct or indirect subsidiary")
    check_meaning(all_depths, transitive)
    with pytest.raises(ValueError, match="single any"):
        check_meaning(all_depths, direct)


@pytest.mark.parametrize("first", [5, 6, None])
def test_overlap_denial_in_either_order_and_concurrently(svc, first):
    def release(n):
        try:
            with svc.tx() as c:
                svc.disclosure(c, list(range(n)), str(n), "version")
        except Denied:
            return False
        return True

    if first:
        assert release(first)
        assert release(first)
        assert not release(11 - first)
    else:
        barrier = threading.Barrier(2)

        def attempt(n):
            barrier.wait(timeout=5)
            return release(n)

        assert sorted(svc.pool.map(attempt, [5, 6])) == [False, True]
