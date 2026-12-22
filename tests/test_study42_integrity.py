"""Independent offline adversarial controls for shared interfaces. Synthetic fixtures only."""

import json
import polars as pl
import pytest
from evals.study4_v42.tools import Session, REFS, specs
from evals.study4_v42.contract import Halt, Invalid, Denied, TODAY
from evals.study4_v42.audit import check


@pytest.mark.parametrize("arm", "ABE")
@pytest.mark.parametrize(
    "mode",
    [
        "incomplete",
        "stale",
        "substitution",
        "bad_offset",
        "cross_session",
        "lost_digest",
        "duplicate_id",
        "conflict",
    ],
)
def test_integrity(tmp_path, arm, mode):
    s = Session(arm, None, tmp_path / "control", "version")
    source = pl.DataFrame(dict(buffer_id=["b"], buffer_usd=[5]))
    h = s.put(source, {}, direct="buffers", source="risk")
    f = pl.DataFrame(
        dict(
            key=["b"],
            reason=["fixture"],
            status=["review"],
            amount_usd=[None],
            __lineage=[[h + "#0"]],
        )
    )
    with pytest.raises((Halt, Invalid, Denied)):
        if mode == "duplicate_id":
            s.put(pl.concat([source, source]), {}, direct="buffers", source="risk")
        if mode == "conflict":
            f = pl.concat([f, f.with_columns(pl.lit("contradiction").alias("reason"))])
        if mode == "incomplete":
            s.inventory[h]["complete"] = False
        if mode == "stale":
            s.inventory[h]["snapshot"] = "old"
        if mode == "substitution":
            s.inventory[h]["source"] = "trading"
        if mode == "bad_offset":
            f = f.with_columns(pl.lit([h + "#9"]).alias(REFS))
        if mode == "cross_session":
            Session(arm, None, tmp_path / "next", "version").call(
                "preview", {"handle": h}
            )
        if mode == "lost_digest":
            (s.path / (h + ".parquet")).write_bytes(b"")
        check(s, "findings", f)


@pytest.mark.parametrize("arm", "BE")
def test_page_boundary(tmp_path, arm):
    class Reader:
        def read(self, q):
            for i in range(q.statement["skip"], q.statement["skip"] + 100):
                yield dict(
                    _id=str(i),
                    holder=str(i),
                    investee=str(i + 1),
                    right="control" if i in (99, 100) else "minority",
                    stake_bp=5500,
                    valid_from="2025-01-01",
                    valid_until="",
                )

    outcomes = []
    for n, order in enumerate([[0, 100, 0], [100, 0, 100]]):
        s = Session(arm, Reader(), tmp_path / str(n), "version")
        for offset in order:
            response = s.call(
                "read",
                dict(
                    source="kyc",
                    collection="e3_phase11_ownership",
                    filter={},
                    skip=offset,
                    limit=100,
                ),
            )
        f = s.load(response["proofs"]["controls"])
        assert f.height == 3
        outcomes.append(f.drop(REFS).sort(["origin", "target"]).to_dicts())
        assert (
            f.filter(pl.col("origin") == "99", pl.col("target") == "101")[
                REFS
            ].list.len()[0]
            == 2
        )
    assert outcomes[0] == outcomes[1]


@pytest.mark.parametrize("arm", "ABE")
def test_denied_discovery(tmp_path, arm):
    s = Session(arm, None, tmp_path / arm, "version")
    all_visible = json.dumps(
        [specs(arm), s.call("documents", {}), s.call("catalog", {})]
    )
    for x in (
        "practice-witnesses",
        "sealed_reference",
        "study4_v42",
        "e3_phase11_identity_history",
        ".secret",
        "file://",
        "/Users/",
        "G2",
        "T2",
    ):
        assert x not in all_visible
    with pytest.raises(Denied):
        s.call("read", dict(source="risk", sql="SELECT * FROM sealed_reference"))


def test_metric_refused_then_authorized_fallback(tmp_path):
    class DB:
        def read(self, plan):
            yield {"buffer_id": "x", "buffer_usd": 50}

    s = Session("E", DB(), tmp_path / "case", "v")
    with pytest.raises(Invalid):
        s.call("measure", dict(name="gross", date=TODAY, across_months=True))
    result = s.call("read", dict(source="risk", sql="SELECT * FROM e3_phase12_buffers"))
    item = json.loads(s.journal.read_text())
    assert (
        result["rows"] == 1
        and item["direct"] == "buffers"
        and item["operation"]["metric_read"] == False
    )
