"""Unscored release and semantic invariants. Test doubles are confined to this file."""

import hashlib
import sqlite3
import threading
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest

from harbor.contract import (
    FIELDS,
    MONTHS,
    OPEN,
    START,
    amount,
    canonical,
    dateplus,
    edition,
    effective,
    reference,
    stamp,
    status,
)
from harbor.graph import direct
from harbor.native import fingerprint
from harbor.planner import Evaluation, Plan, finish, kleene
from harbor.scoped import local_rows, local_source
from harbor.semantics import distribute, evidence_ledger, grade, ownership, policy
from harbor.service import Denied, Service, scenario
from harbor.stream import Stream
from scripts.generate_sources import build, reference_rows
from scripts.publish_graph import verify

D = "2025-12-31"


def plan(source="groups", **kw):
    return Plan(
        release="h16demo", source=source, as_of=D, interpretation="control", **kw
    )


def native(domain="corporate", n=5):
    rows = build(0, n, 11883, domain)
    rows["fx"] = reference_rows()
    return {t: [dict(zip(fields, x)) for x in rows[t]] for t, fields in FIELDS.items()}


@pytest.mark.parametrize("domain", ["retail", "cases", "corporate"])
def test_native_reconciliation(domain):
    d = native(domain, 19)
    verify(d)
    assert all(any(d[t] for t in FIELDS) for _ in [1])
    assert len({p["party"] for p in d["parties"]}) == len(d["parties"])
    if domain == "retail":
        assert not d["trades"] and d["roles"] and d["co_borrowers"]
        assert all(x["scale"] == "personal-1" for x in d["ratings"])
        assert any(a["product"] == "deposit" and not a["bridge"] for a in d["accounts"])
    else:
        assert any(x["valid_from"] > D for x in d["parties"])


@pytest.mark.parametrize(
    "change", ["owner", "currency", "account", "gap", "statement", "duplicate"]
)
def test_reject_malformed_native(change):
    d = native()
    if change == "owner":
        d["lines"][0]["borrower_id"] = "absent"
    if change == "currency":
        d["accounts"][0]["currency"] = "absent"
    if change == "account":
        d["accounts"].pop()
    if change == "gap":
        d["postings"].pop(0)
    if change == "statement":
        d["statements"][0]["balance"] += 1
    if change == "duplicate":
        d["marks"].append(d["marks"][0])
    with pytest.raises((ValueError, KeyError)):
        verify(d)


def test_inventory():
    a = [("1", D, 14), ("2", D, 18)]
    assert fingerprint(a) == fingerprint(reversed(a))
    for other in [
        [],
        a[:1],
        [("3", D, 14), a[1]],
        [("1", START, 14), a[1]],
        [("1", D, 15), ("2", D, 17)],
        a + a,
    ]:
        assert fingerprint(a) != fingerprint(other)


def test_temporal():
    e = {
        "right": "control",
        "holder": "p",
        "investee": "x",
        "disputed": False,
        "valid_from": "2025-11-01",
        "recorded": stamp(D),
    }
    assert not direct([e], MONTHS[-3], MONTHS[-3])
    assert direct([e], MONTHS[-3], D) == [("p", "x")]
    assert not direct([{**e, "right": "minority"}], D, D)
    assert not direct([{**e, "valid_until": "2025-12-30"}], D, D)
    assert (
        reference(D)["section"]["11"] == "C"
        and "11" not in reference(MONTHS[0])["section"]
    )
    assert (
        reference(D)["region"]["TR"] == "142" and reference(D)["region"]["IT"] == "150"
    )
    with pytest.raises(ValueError):
        edition(D, editions=[])
    a = {"recorded": stamp(D), "amount": 12}
    b = {"recorded": stamp(MONTHS[-1]), "amount": 14}
    assert effective([b, a], D, D) == [a]
    assert effective([b, a], D, MONTHS[-1]) == [b]
    with pytest.raises(ValueError):
        effective([a, dict(a, amount=13)], D, D)


def test_graph_exceptions():
    def run(pairs, closure, bad=None):
        people = {p: {"legal_name": p} for p in "abcd"}
        decls = [
            {"party": k, "declared": "complete", "edges": "", "recorded": START}
            for k in people
            if k != bad
        ]
        ownership(people, [], decls, pairs, set(closure), D, D)
        return people

    edges = ["ab", "ac", "bd", "cd"]
    p = run(edges, edges + ["ad"])
    assert (
        p["a"]["descendant_count"] == 3
        and p["a"]["child_count"] == 2
        and p["d"]["root"] == "a"
    )
    assert run(["ab", "cb"], ["ab", "cb"])["b"]["root"] is None
    assert run(["ab", "ba"], ["ab", "ba", "aa", "bb"])["a"]["root"] is None
    assert run([], [], "c")["c"]["root"] is None
    assert run([], [])["c"]["standalone"]
    with pytest.raises(ValueError):
        run(edges, edges)


def world():
    links = defaultdict(lambda: defaultdict(list))
    w = SimpleNamespace(
        links=links,
        unknown=defaultdict(set),
        byid={},
        options={},
        desc={"p": {"a", "b"}},
    )
    for k in "pab":
        w.byid["parties", k] = {
            "_key": ("parties", k),
            "party": k,
            "country": "CA" if k == "a" else "US",
        }
    p = w.byid["parties", "p"]
    links[p["_key"]]["children"] = [w.byid["parties", k] for k in "ab"]
    return w, Evaluation(w), p


@pytest.mark.parametrize(
    "opts,answer",
    [(("a", "b"), True), (("a", "z"), None), (("a", "b", None), None), (("z",), False)],
)
def test_correlated(opts, answer):
    w, ev, p = world()
    key = ("sureties", "123")
    w.byid[key] = {"_key": key, "_choice": "shared"}
    for k in "ab":
        w.unknown[k, "sureties"].add(key)
    w.options["shared"] = opts
    has = ["any", "c.sureties", "s", True]
    assert ev.value(["any", "children", "c", has], p) is answer
    assert ev.value(["every", "children", "c", has], p) is False
    assert (
        ev.value(
            ["and", ["any", "children", "c", has], ["none", "children", "c", has]], p
        )
        is False
    )
    w.options["shared"] = ()
    with pytest.raises(ValueError):
        ev.value(["any", "children", "c", has], p)


def test_binding():
    w, ev, p = world()
    has = ["any", "c.sureties", "s", True]
    ca = ["eq", "$c.country", "CA"]
    w.links["parties", "b"]["sureties"] = [{"_key": ("sureties", "b1")}]
    same = ["any", "children", "c", ["and", ca, has]]
    diff = ["and", ["any", "children", "c", ca], ["any", "children", "c", has]]
    assert ev.value(same, p) is False and ev.value(diff, p)
    w.links["parties", "a"]["sureties"] = w.links["parties", "b"]["sureties"]
    assert ev.value(same, p)
    w.byid["parties", "a"]["country"] = None
    assert ev.value(same, p) is None
    w.links[p["_key"]]["children"] = []
    assert ev.value(same, p) is False
    for quantifier in ("every", "none"):
        assert ev.value([quantifier, "children", "c", ca], p)
    assert kleene("and", [None, False]) is False
    with pytest.raises(ValueError):
        plan(where=["any", "children", "c", ["eq", "$other.country", "DE"]])


def test_reviews():
    def review(age, **kw):
        return dict(
            {
                "review": "x",
                "grade": "BBB",
                "scale": "HC-6-v1",
                "effective": dateplus(D, -age),
                "recorded": D,
                "state": "active",
                "replaces": "",
            },
            **kw,
        )

    def value(records, uncertain=None):
        return grade(records, uncertain or [], D, D, "company")

    a = review(365)
    assert value([a]) == ("BBB", None)
    assert value([review(366)])[1] == "stale"
    assert value([review(0, scale="personal-1")])[1] == "unknown scale"
    assert value([a, review(-1, review="y")]) == ("BBB", None)
    assert value([a, review(0, review="y", state="withdrawn")])[1] == "withdrawn"
    assert value([a, review(365, review="y")])[1] == "tied reviews"
    assert value([a, review(365, review="y", replaces="x", grade="CCC")])[0] == "CCC"
    assert value([a], [review(2, review="y")])[0] is None
    assert value([a], [review(366, review="y")])[0] == "BBB"
    assert value([a], [review(366, review="y", replaces="x")])[0] is None
    assert value([])[0] is None


def test_ledger_and_maturities():
    a = {"currency": "EUR", "opening": 100}
    postings = [
        {
            "currency": "EUR",
            "seq": i,
            "booked": stamp(D),
            "recorded": stamp(D),
            "delta": v,
        }
        for i, v in enumerate([35, -35], 1)
    ]
    assert evidence_ledger(a, None, postings, D, D, True) == (100, 100, "reconstructed")
    assert evidence_ledger(a, None, [], D, D, False)[0] is None
    assert evidence_ledger(a, None, [], D, D, True, False)[1] is None
    with pytest.raises(ValueError):
        evidence_ledger(a, None, postings[1:], D, D, True)
    with pytest.raises(ValueError):
        evidence_ledger(a, {"balance": 99, "entries": 2}, postings, D, D, True)
    r = {"start": START, "end": D, "early": "", "state": "issued"}
    for change, label in [
        ({}, "active"),
        ({"early": dateplus(D, -1)}, "expired"),
        ({"state": "cancelled"}, "cancelled"),
        ({"start": dateplus(D, 1), "end": OPEN}, "future"),
    ]:
        assert status(dict(r, **change), D) == label
    assert (
        amount(50, 10000) == 1
        and amount(-50, 10000) == -1
        and amount(0, 10000) == 0
        and amount(10, None) is None
    )


def test_allocation():
    legs = [{"branch": k, "drawn_usd": 0} for k in "ba"]
    weights = [{"branch": k, "weight_bp": 5000, "authority": "approved"} for k in "ba"]
    f = {"undrawn_usd": 1}
    allocations = distribute(f, legs, weights)
    assert {a["branch"]: a["allocated_usd"] for a in allocations} == {"a": 1, "b": 0}
    assert all(a["allocated_usd"] is None for a in distribute(f, legs, []))
    for invalid in [
        weights + weights,
        weights[:1],
        [dict(weights[0], weight_bp=-10), weights[1]],
    ]:
        with pytest.raises(ValueError):
            distribute(f, legs, invalid)


def test_scenarios():
    a = {"scope": "group", "gross_usd": 115, "undrawn_usd": 15, "limit_usd": 112}
    assert scenario(a, 10, True)["excess_usd"] == 1
    assert not scenario(dict(a, limit_usd=113), 10, True)["breach"]
    assert scenario(dict(a, limit_usd=None), 10, True)["breach"] is None
    assert "breach" not in scenario(a, 10, False)
    r = {
        "scope": "group",
        "basis": "gross",
        "currency": "USD",
        "policy": "a",
        "replaces": "",
        "cap": 112,
        "decision": "approved",
        "authority": "committee",
    }

    def cap(*records):
        return policy(records, "group", D, D)

    assert cap(r) == 112
    for kw in [
        {"basis": "net"},
        {"valid_until": "2024-12-31"},
        {"currency": "EUR"},
        {"scope": "entity"},
        {"decision": "proposed"},
    ]:
        assert cap(dict(r, **kw)) is None
    assert cap(r, dict(r, policy="b")) is None
    assert cap(r, dict(r, policy="b", replaces="a", cap=113)) == 113
    assert cap(r, dict(r, policy="b", replaces="a", decision="revoked")) is None


def test_stream():
    p = plan(
        "postings",
        select={"ccy": "$currency", "amt": "$delta"},
        group_by=["ccy"],
        measures={"n": ["count"], "net": ["sum", "amt"]},
    )
    s = Stream(p)
    for i in range(501):
        s.append({"ccy": "USD", "amt": i, "_ref": [1, "postings", i]})
    row = finish(p, s, None, 0)[0]
    assert row["net"] == 125250 and row["n"] == 501 and len(row["_lineage"]) == 501
    assert [item[2] for item in row["_lineage"]] == list(range(501))
    assert local_source(p) == ["postings"]
    with pytest.raises(ValueError):
        plan("marks", select={"usd": "$usd"}, measures={"total": ["sum", "usd"]})
    with pytest.raises(ValueError):
        plan(select={"key": "$tax_id"})
    with pytest.raises(ValueError):
        plan("parties", where=["sql", "select 1"])


def test_mixed_currency():
    w, ev, p = world()
    w.links[p["_key"]]["accounts"] = [
        {"balance": 1, "currency": c} for c in ["USD", "CAD"]
    ]
    with pytest.raises(ValueError):
        ev.value(["sum", "accounts", "a", ["abs", "$a.balance"]], p)
    p = plan(
        "postings", select={"v": "$delta"}, measures={"n": ["percentile", "v", 0.5]}
    )
    rows = [{"v": 1, "_native": {"v": c}} for c in ["USD", "CAD"]]
    with pytest.raises(ValueError):
        finish(p, rows, None, 0)


def make_service(tmp_path):
    token = "fixture-not-a-service-credential"
    key = hashlib.sha256(token.encode()).hexdigest()
    (tmp_path / "grants.json").write_text(canonical({key: "analyst"}))
    rt = SimpleNamespace(
        meta={"releases": {"h16demo": {}}},
        domain=lambda n: "corporate",
        version="1",
        check=lambda: None,
    )
    svc = Service(rt, tmp_path, tmp_path)
    return (
        svc,
        key,
        {"authorization": "Bearer " + token, "x-interaction": "testing_session_0001"},
    )


def test_job_lifecycle(tmp_path):
    svc, who, h = make_service(tmp_path)
    assert svc.authorize(h)[1] == "analyst"
    event = threading.Event()

    def run(p, progress):
        progress(0, 1)
        event.wait(4)
        progress(1, 1)
        return {"rows": [{"r": 1}, {"r": 2}], "summary": {"status": "complete"}}

    svc.rt.run = run

    def call(op, **args):
        return svc.call(h, op, args, "REST")

    arg = plan(page_size=1).model_dump()

    def submit(key):
        return call("query", plan=arg, idempotency_key=key)["ticket"]

    try:
        key = submit("a")
        assert key == submit("a")
        with pytest.raises(ValueError):
            call("query", plan={**arg, "where": False}, idempotency_key="a")
        call("cancel", ticket=key)
        event.set()
        nxt = submit("b")
        for _ in range(100):
            if call("status", ticket=nxt)["state"] == "completed":
                break
            time.sleep(0.01)
        assert call("status", ticket=key)["state"] == "cancelled"
        assert call("page", ticket=nxt)["rows"] == [{"r": 1}]
        with svc.tx() as c:
            c.execute("insert into revoked values(?)", (who,))
        with pytest.raises(Denied):
            call("page", ticket=nxt)
        with svc.tx() as c:
            c.execute("delete from revoked where owner=?", (who,))
        svc.rt.version = "2"
        with pytest.raises(Denied):
            call("page", ticket=nxt)
        svc.rt.version = "1"
        with svc.tx() as c:
            c.execute("update jobs set expiration=1 where id=?", (nxt,))
        with pytest.raises(ValueError, match="expired"):
            call("page", ticket=nxt)
    finally:
        event.set()
        svc.shutdown.set()
        svc.pool.shutdown()


@pytest.mark.parametrize("first,second", [(5, 6), (6, 5)])
def test_disclosure_orders_and_durability(tmp_path, first, second):
    svc, *_ = make_service(tmp_path)

    def allow(n, v="r"):
        with svc.tx() as c:
            svc.disclosure(c, range(n), "gross", v)

    with pytest.raises(Denied):
        allow(4)
    allow(first)
    allow(first)
    with pytest.raises(Denied):
        allow(second)
    with pytest.raises(Denied):
        allow(first, "r2")
    svc.shutdown.set()
    svc, *_ = make_service(tmp_path)
    with pytest.raises(Denied):
        allow(second)
    svc.shutdown.set()


def test_disclosure_concurrency(tmp_path):
    svc, *_ = make_service(tmp_path)
    gate = threading.Barrier(2)

    def attempt(n):
        gate.wait()
        try:
            with svc.tx() as c:
                svc.disclosure(c, range(n), "metric", "v")
        except Denied:
            return False
        return True

    with ThreadPoolExecutor(max_workers=2) as worker:
        assert sorted(worker.map(attempt, [5, 6])) == [False, True]
    svc.shutdown.set()


@pytest.mark.parametrize(
    "role", ["relationship", "aggregate", "aggregate2", "scenario"]
)
def test_formula_policy(tmp_path, role):
    svc, *_ = make_service(tmp_path)
    with pytest.raises(Denied):
        svc.policy(plan(select={"derived": ["sub", "$limit_usd", "$gross_usd"]}), role)
    with pytest.raises(Denied):
        svc.policy(plan(where=["gt", "$headroom_usd", 0]), role)
    svc.shutdown.set()


def test_reference_mark_gap_handling():
    rows = native()
    st = rows["statements"].pop(0)
    later = next(m for m in rows["marks"] if m["valued"] == D)
    rows["marks"].remove(later)
    with pytest.raises(ValueError):
        verify(rows)
    verify(
        rows,
        [("statements", st["account"], st["close_day"]), ("marks", later["trade"], D)],
    )


def test_unverified_descendant():
    _w, e, p = world()
    p["_uncertain_relations"] = {"children"}
    assert e.value(["count", "children", "c", True], p) is None
    assert e.value(["none", "children", "c", ["eq", "$c.country", "BR"]], p) is None
    assert e.value(["any", "children", "c", ["eq", "$c.country", "CA"]], p) is True


def test_shared_value_and_extrema():
    p = plan(
        "parties",
        select={"amount": "$collateral_usd"},
        measures={"gross": ["sum", "amount"]},
    )
    a = [
        {"_ref": [0, "parties", k], "_assets": [("shared", 30), (k, 20)], "amount": 50}
        for k in "abc"
    ]
    assert finish(p, a, None, 0)[0]["gross"] == 90
    with pytest.raises(ValueError):
        plan(
            "parties",
            select={"v": ["mul", "$collateral_usd", 0.7]},
            measures={"v": ["sum", "v"]},
        )
    w, e, r = world()
    w.links[r["_key"]]["postings"] = [
        {"delta": v, "currency": "EUR", "seq": i} for i, v in enumerate([-3, -3, 1])
    ]
    assert e.value(["argmin", "postings", "p", "$p.delta", "$p.seq"], r) == [0, 1]


def test_transfer_and_historical_read_paths():
    from harbor.semantics import World

    rows = native("retail", 2)
    db = sqlite3.connect(":memory:")
    db.execute(
        "create table decisions(directory,local_id,status,kyc,options,may_miss,valid_from,valid_until,recorded,packet)"
    )
    who = {r["registration"]: r["party"] for r in rows["parties"]}
    directory = {
        "customers": "company_no",
        "borrowers": "registry_no",
        "subjects": "registration",
    }
    deposit = next(a for a in rows["accounts"] if a["product"] == "deposit")
    original = deposit["cif"]
    cif = "deposit-only"
    rows["customers"].append(
        dict(next(r for r in rows["customers"] if r["cif"] == original), cif=cif)
    )
    deposit["cif"] = cif
    for h in rows["holders"]:
        if h["account"] == deposit["account"] and h["cif"] == original:
            h["cif"] = cif
    for t, f in directory.items():
        for r in rows[t]:
            number = r[FIELDS[t][0]]
            party = who[r[f]]
            if number == cif:
                first = party
                second = next(k for k in who.values() if k != party)
                periods = [(START, "2024-12-31", first), ("2025-01-01", OPEN, second)]
            else:
                periods = [(START, OPEN, party)]
            for start, end, k in periods:
                db.execute(
                    "insert into decisions values(?,?,?,?,?,?,?,?,?,0)",
                    (t, number, "matched", k, "[]", 0, start, end, stamp(start)),
                )

    class NoControl:
        def scope(self, name, packet, pairs, links):
            assert not pairs
            return set()

    fx = {r["currency"]: r["rate"] for r in rows["fx"] if r["valued"] == D}
    w = World(
        rows,
        db,
        NoControl(),
        "h16demo",
        0,
        D,
        D,
        fx,
        reference(D),
        ledger=True,
        trace_history=True,
    )
    acc = deposit["account"]
    found = [r for r in w.rows["postings"] if r["account"] == acc]
    assert {r["owner"] for r in found} == {first, second}
    assert all(
        r["owner"] == (first if r["booked"][:4] < "2025" else second) for r in found
    )
    assert len([r for r in w.rows["statements"] if r["account"] == acc]) == 13
    assert all(r["owner"] == r["historical_root"] for r in found)
    joint = w.links["accounts", acc]["holders"]
    assert sum(r["allocated_balance"] for r in joint) == deposit["balance"]
    assert len({r["_key"] for r in found}) == len(found)


def test_ledger_by_value_day():
    data = {
        "postings": [
            {
                "account": "a",
                "seq": 1,
                "booked": stamp(D),
                "recorded": stamp(D),
                "value_day": "2026-01-01",
            }
        ]
    }
    assert len(local_rows(data, plan("postings"), 0).rows["postings"]) == 1
    assert not local_rows(data, plan("postings", date_basis="value"), 0).rows[
        "postings"
    ]
