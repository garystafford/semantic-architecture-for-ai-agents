"""Regression coverage for member, product, date and control semantics."""

import copy

import httpx
import pytest
from tests.test_harbor_contrasts import D, project
from tests.test_harbor_repairs import plan, svc  # noqa: F401

from demo.analyst import ExceptionGroup, access_refusal, check_meaning, mark_day
from harbor.contract import FIELDS
from harbor.native import fingerprint
from harbor.planner import Evaluation
from harbor.runtime import Runtime
from harbor.service import Denied
from scripts.scenario_cases import observations
from scripts.publish_graph import ReplayedPacket, verify


def collect(world, p):
    items = []
    stats = [0, 0, 0]
    Runtime._collect(None, world, Evaluation(world), p, set(p.subjects), items, stats)
    return [{k: v for k, v in x.items() if not k.startswith("_")} for x in items], stats


@pytest.mark.parametrize("anchor", ["P", "A", "B"])
def test_members_and_exact(anchor):
    w = project("C1", "mixed_business")
    kw = {"subjects": [anchor], "select": {"id": "$party", "industry": "$activity"}}
    p = plan("parties", **kw)
    assert [row["id"] for row in collect(w, p)[0]] == [anchor]
    q = "List all legal parties within this group by activity"
    with pytest.raises(ValueError, match="group_members"):
        check_meaning(q, p)
    expanded = plan("parties", subject_scope="group_members", **kw)
    check_meaning(q, expanded)
    rows, stats = collect(w, expanded)
    assert {row["id"]: str(row["industry"]) for row in rows} == {
        "A": "28",
        "P": "64",
        "B": "46",
    }
    assert len(rows) == 3 and stats[1] == 0


def test_members_do_not_infer_through_conflict_or_cycle():
    for case in ["cycle", "conflicting_roots"]:
        w = project("G2", case)
        member = next(iter(w.quarantine))
        rows, stats = collect(
            w,
            plan(
                "parties",
                subject_scope="group_members",
                subjects=[member],
                select={"id": "$party"},
            ),
        )
        assert not rows and stats[1]
    w = project("G1", "diamond")
    rows, _ = collect(
        w,
        plan(
            "parties",
            subject_scope="group_members",
            subjects=["P", "A"],
            select={"id": "$party"},
        ),
    )
    assert len(rows) == len({r["id"] for r in rows}) >= 3


def test_scope_is_authorized_and_explicit(svc):  # noqa: F811
    p = plan(
        "parties",
        subjects=["P"],
        subject_scope="group_members",
        select={"id": "$party"},
    )
    svc.policy(p, "analyst")
    for role in ["relationship", "aggregate", "retail", "scenario"]:
        with pytest.raises(Denied):
            svc.policy(p, role)
    for source, sel in [("groups", ["P"]), ("parties", []), ("lines", ["P"])]:
        with pytest.raises(ValueError):
            plan(source, subject_scope="group_members", subjects=sel)


@pytest.mark.parametrize(
    "f,k,rel,count",
    [
        ("I1", "unmatched_active", "sureties", 1),
        ("I1", "unmatched_empty", "sureties", 0),
        ("P4", "source_only", "lines", 0),
    ],
)
def test_directory_preserves_unknown_owner_and_local_counts(f, k, rel, count):
    w = project(f, k)
    p = plan(
        "borrowers",
        where=["eq", "$borrower_id", "BU"],
        select={
            "owner": "$owner",
            "id": "$borrower_id",
            "n": ["count", rel, "r", True],
        },
    )
    rows, _ = collect(w, p)
    assert rows == [{"id": "BU", "owner": None, "n": count}]
    p = plan(
        "borrowers",
        where=["eq", "$borrower_id", "not present"],
        select={"n": ["count", rel, "r", True]},
    )
    assert not collect(w, p)[0]


def test_alias_and_type_validation():
    w = project("R1", "alias")
    p = plan(
        "parties",
        subjects=["A"],
        where=["eq", "$kind", "individual"],
        select={"name": "$legal_name", "reg": "$registration"},
    )
    assert p.where[-1] == "person"
    assert collect(w, p)[0] == [{"name": "Aurora", "reg": "RA"}]
    with pytest.raises(ValueError, match="Unknown kind"):
        plan("parties", where=["eq", "$kind", "not-a-type"])
    with pytest.raises(ValueError, match="registration identifier"):
        check_meaning(
            "What registration and balance does this customer have?",
            plan("parties", subjects=["X"], select={"code": "$country"}),
        )


@pytest.mark.parametrize("op", ["eq", "ne", "gt", "lt", "le", "ge", "in"])
def test_null_comparisons_are_not_membership(op):
    with pytest.raises(ValueError, match="comparison to null"):
        plan("accounts", where=[op, "$closed", None])
    w = project("F2", "dormant")
    p = plan("accounts", select={"id": "$account", "bal": "$balance"})
    assert collect(w, p)[0] == [{"id": "L0", "bal": 10000}]


def test_date_grain_and_missing_fx():
    q = "Show the closing mark, amount and currency of each trade"
    p = plan(
        "marks",
        where=["eq", "$valued", D],
        select={"id": "$trade", "value": "$amount", "usd": "$usd"},
    )
    check_meaning(q, p)
    w = project("F6", "stale")
    assert collect(w, p)[0] == [{"id": "FX1", "value": 11300, "usd": None}]
    for where in (True, ["eq", "$valued", "2025-11-30"], ["or", p.where, True]):
        with pytest.raises(ValueError, match="valuation day"):
            check_meaning(q, plan("marks", where=where))
    assert mark_day("mark on april 3, 2025", D) == "2025-04-03"
    assert mark_day("marks on april 3 and june 5, 2025", D) is None
    assert mark_day("marks on april 3 and 5, 2025", D) is None


def test_replay_and_malformed_inputs():
    d = observations("P3", "replay")
    original = d["postings"][:-1]
    issued = {
        "postings": fingerprint(
            [tuple(r[k] for k in FIELDS["postings"]) for r in original]
        )
    }
    before = copy.deepcopy(d)
    with pytest.raises(ReplayedPacket) as ack:
        verify(d, issued=issued)
    receipt = ack.value.receipt
    assert (
        d == before
        and receipt["unique_rows"] == len(original)
        and receipt["additional_contributions"] == 0
    )
    assert len(receipt["duplicates"]) == 1
    with pytest.raises(ValueError, match="conflicting duplicate"):
        verify(observations("P3", "conflict"), issued=issued)
    with pytest.raises(ValueError, match="issued inventory"):
        verify(d, issued={"postings": fingerprint([])})
    with pytest.raises(ValueError, match="missing source packet: roles"):
        verify(observations("P1", "absent_packet"))


def test_only_verified_transport_denials():
    def error(code=403, body=b'{"error":"Access denied"}', path="/mcp"):
        req = httpx.Request("POST", "http://localhost" + path)
        res = httpx.Response(code, content=body, request=req)
        return httpx.HTTPStatusError("no", request=req, response=res)

    assert access_refusal(
        ExceptionGroup("wrapper", [ExceptionGroup("inner", [error()])])
    )
    for e in (error(500), error(body=b""), error(path="/other"), ValueError()):
        assert not access_refusal(ExceptionGroup("wrapper", [e]))
        assert not access_refusal(ExceptionGroup("wrapper", [e, error()]))


def test_issue_gate_receipts_are_bound_to_a_separate_issue(tmp_path, monkeypatch):
    import json

    from harbor.contract import canonical
    from scripts import publish_graph

    original = observations("P3", "baseline")["postings"]

    def tuples(rows):
        return [tuple(r[f] for f in FIELDS["postings"]) for r in rows]

    expected = {"postings": fingerprint(tuples(original))}

    class Reader:
        name = "h16test"

        def __init__(self):
            self.manifest = {"parts": {"0": expected}}

        def rows(self, t, part, verify):
            assert t == "postings" and part == 0 and verify is False
            return tuples(self.packet)

    def fail_count(reader):
        raise ValueError("postings universe")

    monkeypatch.setattr(publish_graph, "counts", fail_count)
    monkeypatch.setenv("HC16_HOME", str(tmp_path))
    origin = tmp_path / "private" / "h16test"
    origin.mkdir(parents=True)
    (origin / "0.control").write_text(canonical(expected))
    r = Reader()
    for variant in ["replay", "conflict"]:
        r.packet = observations("P3", variant)["postings"]
        with pytest.raises(
            ReplayedPacket if variant == "replay" else ValueError
        ) as error:
            publish_graph.issue(r, tmp_path, None)
        if variant == "conflict":
            assert "conflicting duplicate" in str(error.value)
    saved = list(origin.glob("*.replay.json"))
    assert (
        len(saved) == 1
        and json.loads(saved[0].read_text())["issued_inventory"] == expected["postings"]
    )
    assert not list(tmp_path.glob("*.sqlite"))


def test_missing_mark_keeps_the_trade():
    p = plan("trades", select={"id": "$trade", "gross": "$gross_usd"})
    check_meaning(
        "Show all trades and their closing gross exposure in USD. Preserve missing valuations.",
        p,
    )
    w = project("F6", "missing")
    assert collect(w, p)[0] == [{"id": "FX1", "gross": None}]
