"""No network, databases, secret material, answer keys or model requests."""

from collections import Counter
from types import SimpleNamespace
import polars as pl
import pytest

from .contract import (
    Analyst,
    Denied,
    Invalid,
    Halt,
    TODAY,
    PRIOR,
    QUESTIONS,
    schedule,
    filehash,
)
from .tools import Session, specs, REFS
from .queries import compile_read
from .run import Ledger, execute
from .audit import check, verify_submission
from .relations import transform
from .measures import allocations, net, facilities, gross


def test_matching():
    rows = schedule("scored")
    assert len(rows) == len(set(rows)) == 54
    assert len(schedule("preflight")) == 3
    assert {q for _, q, _ in schedule("preflight")} == {"S0"}
    assert set(QUESTIONS) == {f"S{i}" for i in range(7)}
    orders = Counter()
    for i in range(0, 54, 3):
        block = rows[i : i + 3]
        assert len({(r, q) for r, q, _ in block}) == 1
        orders["".join(a for _, _, a in block)] += 1
    assert len(orders) == 6 and set(orders.values()) == {3}
    for q in list(QUESTIONS)[1:]:
        arms = [a for _, case, a in rows if q == case]
        assert all(set(arms[j::3]) == set("ABE") for j in range(3))


@pytest.mark.parametrize("stage", ["preflight", "scored", "local"])
def test_unreleased(stage):
    with pytest.raises(Halt):
        execute({"stage": stage, "cap_micro": 1000000000})


def test_reservation():
    l = Ledger(6529999)
    with pytest.raises(Halt):
        l.reserve()
    l.cap_micro += 1
    l.reserve()
    with pytest.raises(Halt):
        l.reserve()
    with pytest.raises(Halt):
        l.charge(None)
    assert (
        l.charge(SimpleNamespace(input_tokens=100, output_tokens=10))["micro_usd"]
        == 350
    )
    with pytest.raises(Halt):
        l.reserve()


def test_equivalent_access(tmp_path):
    a, b, e = [Session(k, None, tmp_path / k, "v") for k in "ABE"]
    assert b.allowed == a.allowed | {"ontology"} and e.allowed == b.allowed | {
        "measure"
    }
    assert specs("B")[:-1] == specs("A") and specs("E")[:-1] == specs("B")
    for key in ("documents", "catalog"):
        assert a.call(key, {}) == b.call(key, {}) == e.call(key, {})
    assert len(a.call("documents", {})) == 13
    for word in (
        "implementation",
        "documentation.py",
        "grader",
        "sql",
        "draft",
        "github",
    ):
        assert a.call("documents", {"query": word}) == []
    with pytest.raises(Denied):
        a.call("ontology", {"date": TODAY})
    with pytest.raises(Denied):
        b.call("batch", dict(steps=[dict(tool="measure", args={})]))
    with pytest.raises(Invalid):
        e.call("measure", dict(name="gross", date=TODAY, group_by="month"))
    with pytest.raises(Invalid):
        e.call("measure", dict(name="net", date=PRIOR, handle="?"))


@pytest.mark.parametrize(
    "request_data",
    [
        dict(source="risk", sql="DELETE FROM e3_phase12_limits"),
        dict(source="risk", sql="SELECT * FROM e3_phase12_support"),
        dict(source="core", sql="SELECT * FROM pg_catalog.pg_tables"),
        dict(source="kyc", collection="e3_phase11_parties", pipeline=[{"$out": "foo"}]),
        dict(source="kyc", collection="e3_phase11_identity_history", filter={}),
        dict(source="risk", sql="SELECT * FROM e3_phase12_limits;SELECT 1"),
        dict(source="risk", sql="SELECT * FROM sealed_answers"),
    ],
)
def test_denied(request_data):
    with pytest.raises((Denied, Invalid)):
        compile_read(Analyst(), request_data)


def test_exploration_not_evidence():
    assert (
        compile_read(
            Analyst(), dict(source="risk", sql="SELECT * FROM e3_phase12_limits")
        ).direct
        == "limits"
    )
    assert (
        compile_read(
            Analyst(),
            dict(source="risk", sql="SELECT 42 AS limit_id FROM e3_phase12_limits"),
        ).direct
        is None
    )


@pytest.mark.parametrize("rev", [False, True])
def test_cross_batch(tmp_path, rev):
    s = Session("B", None, tmp_path / "b", "v")
    rows = [("a", "b", "2025-01-01", ""), ("b", "c", "2024-01-01", TODAY)]
    for a, b, d, u in rows[::-1] if rev else rows:
        s.put(
            pl.DataFrame(
                [
                    dict(
                        _id=a,
                        holder=a,
                        investee=b,
                        valid_from=d,
                        valid_until=u,
                        right="control",
                        stake_bp=7000,
                    )
                ]
            ),
            {},
            source="kyc",
            direct="ownership",
        )
    x = s.load(s.reason(TODAY)["controls"])
    assert x.height == 3
    assert (
        x.filter(pl.col("origin") == "a", pl.col("target") == "c")[REFS].list.len()[0]
        == 2
    )
    assert s.load(s.reason(PRIOR)["controls"]).height == 1


def test_full_set(tmp_path):
    s = Session("A", None, tmp_path / "a", "v")
    h = s.put(
        pl.DataFrame({"buffer_id": list(range(205))}),
        {},
        source="risk",
        direct="buffers",
    )
    assert s.call("evidence", {"handle": h, "row": 204})["items"][0]["keys"] == {
        "buffer_id": 204
    }
    assert len(s.preview(h)["preview"]) == 100
    assert len(s.preview(h, 200)["preview"]) == 5
    x = transform(
        [s.load(h)], dict(op="group", by=[], aggregates={"n": ["count", "buffer_id"]})
    )
    assert x["n"][0] == 205 and x[REFS].list.len()[0] == 205
    with pytest.raises(Invalid):
        transform([x], dict(op="derive", columns={REFS: None}))
    with pytest.raises(Denied):
        Session("B", None, tmp_path / "z", "v").load(h)
    (s.path / (h + ".parquet")).write_bytes(b"truncated")
    with pytest.raises(Halt):
        s.load(h)


def claim(i, p, o, n, d=100, r=2):
    return dict(
        claim=i,
        pool=p,
        obligation=o,
        capacity=n,
        demand=d,
        rank=r,
        eligible=True,
        cap=100,
    )


def test_residual():
    a = [
        claim("a", "p", "x", 80, r=1),
        claim("b", "q", "x", 30),
        claim("c", "q", "y", 30),
    ]
    assert allocations(a) == {"a": 80, "b": 5, "c": 25}
    assert allocations(a[::-1]) == allocations(a)
    with pytest.raises(Invalid):
        allocations(a + a)


def test_competing():
    a = [
        claim("a", "p", "x", 100),
        claim("b", "p", "y", 100),
        claim("c", "q", "x", 100),
    ]
    assert allocations(a) == {"a": 0, "b": 100, "c": 100}
    assert allocations([{**x, "recognized": 10} for x in a], True) == dict(
        a=10, b=10, c=10
    )
    assert (
        net(pl.DataFrame(dict(key=["a"], gross=[20], protection=[25])))["net"][0] == 0
    )


def frame(**cols):
    return pl.DataFrame(cols).with_columns(pl.lit(["a#0"]).alias(REFS))


def test_dated():
    t = dict(
        identity=frame(
            directory=["customers", "borrowers", "counterparties"],
            local_id=["u", "v", "w"],
            status=["matched"] * 3,
            kyc=["k"] * 3,
        ),
        accounts=frame(
            account=["a", "b"],
            cif=["u", "u"],
            loan_ref=["s", "s"],
            ccy=["USD", "USD"],
            closing_minor=[1000, 2000],
            opened=["2020"] * 2,
        ),
        lines=frame(
            line_id=["l"],
            borrower_id=["v"],
            servicing_ref=["s"],
            currency=["USD"],
            committed_minor=[5000],
        ),
        fx=frame(
            rate_date=[TODAY, PRIOR], ccy=["USD", "USD"], usd_per_10000=[10000, 10000]
        ),
        terms=frame(line_id=["l"], as_of=[PRIOR], committed_minor=[4500]),
        history=frame(
            account=["a", "b"], as_of=[PRIOR] * 2, balance_minor=[1000, 1500]
        ),
        marks=frame(
            trade_id=["t"],
            cp_id=["w"],
            ccy=["USD"],
            mark_date=[PRIOR],
            exposure_minor=[500],
        ),
        sureties=frame(
            obligor=["v"], currency=["USD"], expires=["2027"], face_minor=[100]
        ),
    )
    assert facilities(t, TODAY).select("drawn", "undrawn").row(0) == (30, 20)
    assert facilities(t, PRIOR).select("drawn", "undrawn").row(0) == (25, 20)
    assert gross(t, PRIOR).select("missing_inception", "review", "gross").row(0) == (
        True,
        True,
        None,
    )
    assert facilities({**t, "fx": t["fx"].clear()}, TODAY)["review"][0]
    with pytest.raises(Invalid):
        gross({**t, "marks": pl.concat([t["marks"]] * 2)}, PRIOR)


def test_submit(tmp_path):
    s = Session("A", None, tmp_path / "a", "v")
    h = s.put(
        pl.DataFrame(
            {"_id": [str(i) for i in range(25000)], "is_parent": [True] * 25000}
        ),
        {},
        source="kyc",
        direct="parties",
    )
    f = s.load(h).select(
        pl.col("_id").alias("root_id"),
        pl.lit("review").alias("status"),
        pl.lit("test").alias("reason"),
        REFS,
    )
    with pytest.raises(Invalid):
        check(s, "coverage", f.head(100))
    with pytest.raises(Invalid):
        check(s, "coverage", f.with_columns(pl.lit("fake").alias("root_id")))
    c = s.put(f, {}, [h])
    t = (
        f.clear()
        .rename({"root_id": "key"})
        .with_columns(pl.lit(None).alias("amount_usd"))
    )
    empty = s.put(t, {}, [h])
    result = s.call(
        "submit",
        dict(
            summary="Blank test, ungraded", findings=empty, coverage=c, exclusions=empty
        ),
    )
    verify_submission(s.path, result["committed"], "v")
    with pytest.raises(Halt):
        verify_submission(s.path, result["committed"], "changed")
    with pytest.raises(Denied):
        s.call("documents", {})
    s.journal.write_text("tampered")
    with pytest.raises(Halt):
        verify_submission(s.path, result["committed"], "v")
