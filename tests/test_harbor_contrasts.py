"""Isolated native fixtures for paired business checks. Never import into service images."""

import sqlite3

import pytest

from demo.analyst import check_calculation, compact_plan
from harbor.contract import DIRS, FIELDS, canonical, reference
from harbor.planner import Evaluation, Plan
from harbor.semantics import World
from scripts.scenario_cases import JAN, D, cases, observations
from scripts.publish_graph import verify


class Closure:
    """Independent unit test stand-in only. Real inference is separately checked on Docker."""

    def scope(self, name, packet, edges, links):
        current = set(edges)
        while True:
            nxt = current | {(x, b) for x, y in current for a, b in current if a == y}
            if nxt == current:
                return current
            current = nxt


def project(family, v, day=D, known=D):
    d = observations(family, v)
    ix = sqlite3.connect(":memory:")
    ix.execute(
        "create table decisions(directory,local_id,status,kyc,options,may_miss,valid_from,valid_until,recorded,packet)"
    )
    registrations = {r["registration"]: r["party"] for r in d["parties"]}
    for t in DIRS.values():
        for r in d[t]:
            key = r[FIELDS[t][0]]
            reg = r[FIELDS[t][3]]
            options = (
                [registrations[x] for x in r["bounds"].split(",") if x]
                if r["authority"] == "Registry"
                else []
            )
            ix.execute(
                "insert into decisions values(?,?,?,?,?,?,?,?,?,0)",
                (
                    t,
                    key,
                    "decision",
                    registrations.get(reg),
                    canonical(options),
                    int(r["may_miss"]),
                    r["valid_from"],
                    r["valid_until"],
                    r["recorded"],
                ),
            )
    fx = {r["currency"]: r["rate"] for r in d["fx"] if r["valued"] == day}
    return World(
        d,
        ix,
        Closure(),
        "h16test",
        0,
        day,
        known,
        fx,
        reference(day),
        ledger=True,
        flows=True,
        from_day="2025-12-01" if day >= D else None,
        trace_history=True,
    )


def test_case_contract():
    assert len(cases()) == 30
    assert sum(map(len, cases().values())) == 231


@pytest.mark.parametrize(
    "variant,want",
    [
        ("common_root", True),
        ("optional_owner", None),
        ("across_roots", None),
        ("same_variable", True),
    ],
)
def test_identity_possibility(variant, want):
    w = project("I3", variant)
    ev = Evaluation(w)
    root = w.byid["groups", "P"]
    assert ev.value(["any", "sureties", "g", True], root) is want
    assert ev.value(
        ["every", "children", "c", ["any", "c.sureties", "s", True]], root
    ) is (None if variant == "across_roots" else False)
    assert root["gross_usd"] is None


@pytest.mark.parametrize(
    "variant,value",
    [
        ("absent_registration", None),
        ("conflicting_registration", None),
        ("separate_roles", "DE"),
    ],
)
def test_registration(variant, value):
    w = project("C1", variant)
    assert w.people["P"]["country"] == value
    assert w.people["P"]["headquarters"] == "JP" and w.people["P"]["sites"] == [
        "CA",
        "US",
    ]


@pytest.mark.parametrize("variant", [v for v in cases()["C2"]])
def test_review_controls(variant):
    p = project("C2", variant).people["P"]
    expected = {
        "upgrade": "BBB",
        "downgrade": "BB",
        "boundary": "BBB",
        "day365": "BBB",
        "replaced": "BBB",
        "multiple_subjects": "BBB",
    }
    assert p["grade"] == expected.get(variant)


@pytest.mark.parametrize(
    "variant,grade",
    [
        ("unbounded_newer", None),
        ("excluded", "BBB"),
        ("irrelevant", "BBB"),
        ("supersedes", None),
    ],
)
def test_unresolved_risk(variant, grade):
    assert project("C3", variant).people["P"]["grade"] == grade


@pytest.mark.parametrize("variant", [v for v in cases()["F4"]])
def test_movement_twins(variant):
    w = project("F4", variant)
    m = w.byid["movements", ("A", "EUR")]
    ev = Evaluation(w)
    qualify = ["and", ["gt", "$f.maturity", D], ["le", "$f.maturity", "2026-03-31"]]
    assert ev.value(["any", "lines", "f", qualify], m) == (
        variant not in ("day91", "wrong_currency")
    )
    assert ev.value(["any", "lines", "f", ["and", qualify, "$f.shared"]], m) == (
        variant in ("shared_subset", "all_legs", "parent_comparison")
    )
    assert m["movement_minor"] == (
        -30
        if variant == "shared_subset"
        else -40
        if variant in ("wrong_currency", "day90", "day91")
        else -60
    )
    assert m["group_movement_minor"] == m["movement_minor"] + 40


@pytest.mark.parametrize("variant", cases()["F7"])
def test_weight_twins(variant):
    if variant in ("negative", "overlap", "incomplete", "invalid_total"):
        with pytest.raises(ValueError):
            project("F7", variant)
        return
    w = project("F7", variant)
    allocations = w.rows["allocations"]
    if variant == "no_rule":
        assert all(a["allocated_usd"] is None for a in allocations)
    else:
        assert (
            sum(a["allocated_usd"] for a in allocations)
            == w.rows["lines"][0]["commitment_usd"]
        )
        if variant == "residual":
            assert {a["branch"]: a["allocated_usd"] for a in allocations} == {
                "A": 51,
                "B": 50,
            }


@pytest.mark.parametrize("variant", cases()["F8"])
def test_limit_twins(variant):
    from harbor.service import scenario

    p = project("F8", variant).byid["groups", "P"]
    assert p["gross_usd"] == 115 and p["undrawn_usd"] == 15
    ans = scenario(p, 10, variant != "scenario_only")
    assert ans["hypothetical_usd"] == 113
    assert ans.get("breach") is {
        "approved": True,
        "breach": True,
        "equality": False,
        "replaced": False,
    }.get(variant)


def test_transfer_dates():
    orig = project("G1", "late_current")
    revised = project("G1", "late_restated", known=JAN)
    assert orig.people["A"]["root"] != "Q"
    assert revised.people["A"]["root"] == "Q"
    for v in ("cycle", "conflicting_roots", "missing_declaration", "dispute"):
        assert project("G2", v).people["A"]["root"] is None


def test_distinct_assets():
    p = project("F5", "shared").byid["groups", "P"]
    assert p["collateral_usd"] == 500 and p["gross_usd"] == 1500
    with pytest.raises(ValueError):
        project("F5", "owner_conflict")


def test_correction_and_release():
    d = observations("F2", "correction")
    verify(d)
    a = project("F2", "correction").rows["accounts"][0]
    b = project("F2", "correction", known=JAN).rows["accounts"][0]
    assert a["balance"] == 10120 and b["balance"] == 10220
    verify(observations("F3", "renewed"))


def test_privacy_and_calculation():
    p = Plan(
        source="parties",
        release="h16sample",
        as_of=D,
        select={"n": "$name"},
        interpretation="label",
        parent_ticket="private",
    )
    assert "parent_ticket" not in compact_plan(p.model_dump())
    with pytest.raises(ValueError):
        check_calculation("What proportion is this?", p)
    check_calculation(
        "What proportion is this?",
        p.model_copy(update={"select": {"p": ["div", "$drawn_usd", "$gross_usd"]}}),
    )


def test_gap_sequence_and_closure():
    from copy import deepcopy

    from scripts.generate_sources import build
    from scripts.load_sources import omit_observations

    contracts = build(0, 1, 12, "corporate")
    observed = deepcopy(contracts)
    account, when, _, n, *_ = observed["statements"][0]
    manifest = {"declared_gaps": {}, "entry_controls": {}}
    omit_observations(contracts, observed, manifest, 0, [("statements", account, when)])
    assert manifest["entry_controls"][when][account] == n
    assert len(observed["statements"]) == len(contracts["statements"]) - 1
    d = observations("F3", "day0")
    close = next(s for s in d["statements"] if s["close_day"] == D)
    d["statements"].remove(close)
    gaps = [("statements", close["account"], D)]
    verify(d, gaps)
    d["postings"][-1]["delta"] += 1
    with pytest.raises(ValueError, match="unsettled"):
        verify(d, gaps)


def test_partial_ancestry_reaches_relations():
    w = project("G2", "conflicting_roots")
    q = w.byid["groups", "P"]
    assert q["members"] is None and q["gross_usd"] is None
    ev = Evaluation(w)
    assert ev.value(["none", "accounts", "a", True], q) is None
    assert ev.value(["sum", "lines", "f", "$f.gross_usd"], q) is None


def test_native_proof_dated_mark():
    from scripts.source_proof import Proof, observed_close

    rows = observations("F6", "corrected")["marks"]
    assert observed_close(rows, "trade", "amount") == observed_close(
        list(reversed(rows)), "trade", "amount"
    )
    assert observed_close(rows, "trade", "amount")["FX1", D] != 12345
    proof = Proof("test", {})
    proof.observe(observations("F6", "missing"))
    assert D in proof.incomplete


def test_ambiguous_model_action_is_never_executed():
    from demo.analyst import parse_action

    with pytest.raises(ValueError, match="duplicate key"):
        parse_action(
            '{"operation":"query","arguments":{"plan":{"select":{"x":"$a","x":"$b"}}}}'
        )
    with pytest.raises(ValueError, match="duplicate key"):
        parse_action('{"operation":"find","operation":"query","arguments":{}}')
    with pytest.raises(ValueError, match="arguments object"):
        parse_action('{"operation":"query","arguments":[]}')
    assert parse_action(
        '{"operation":"query","arguments":{"select":{"a":"$x","b":"$y"}}}'
    )["arguments"]["select"] == {"a": "$x", "b": "$y"}
