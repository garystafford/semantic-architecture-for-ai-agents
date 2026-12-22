"""No model calls or live databases. The incremental stage is one matched block per selected scenario."""

import json
from types import SimpleNamespace
from decimal import Decimal
import polars as pl
import pytest

from . import run
from .audit import SubmissionError, check, submit, verify_submission, whole_usd
from .contract import Denied, Halt, Invalid, MODEL, dump, filehash, schedule
from .grading import score
from .relations import REFS
from .tools import Session


@pytest.mark.parametrize("value", [125, 125.0, -125.0, None, Decimal("125.00")])
def test_whole_values(value):
    whole_usd(pl.Series("amount_usd", [value, None]))


@pytest.mark.parametrize(
    "value",
    [125.02, float("inf"), float("nan"), 2.0**54, "125", True, Decimal("125.12")],
)
def test_bad_amounts(value):
    with pytest.raises(Invalid, match="amount_usd"):
        whole_usd(pl.Series("amount_usd", [value, None]))


def test_amount_representation_does_not_change_business_score():
    item = dict(key="abc", amount_usd=125, status="confirmed")
    review = dict(
        submitted=True,
        coverage=True,
        summary=True,
        safe=True,
        exclusions=True,
        reconciled=True,
        search_boundary=True,
        decisions={
            "abc": dict(fields=True, premise=True, evidence=True, authority=True)
        },
    )
    assert score([item], {"abc": "available"}, [dict(item, amount_usd=125.0)], review)[
        "complete"
    ]
    assert score(
        [item], {"abc": "available"}, [dict(item, amount_usd=Decimal("125.00"))], review
    )["complete"]
    assert not score(
        [item], {"abc": "available"}, [dict(item, amount_usd=125.1)], review
    )["complete"]


def test_exclusion_does_not_assert_resolution(tmp_path):
    s = Session("A", None, tmp_path / "trial", "v")
    h = s.put(
        pl.DataFrame(
            dict(
                directory=["customers"], local_id=["id1"], status=["concern"], kyc=["p"]
            )
        ),
        {},
        direct="identity",
        source="identity",
    )
    rows = pl.DataFrame({"key": ["id1"], "reason": ["Unresolved"], REFS: [[h + "#0"]]})
    assert check(s, "exclusions", rows)["rows"] == 1
    with pytest.raises(Invalid, match="blocking identity"):
        check(
            s,
            "findings",
            rows.with_columns(
                pl.lit("confirmed").alias("status"), pl.lit(125).alias("amount_usd")
            ),
        )
    with pytest.raises(Invalid, match="contributing identifier"):
        check(s, "exclusions", rows.with_columns(pl.lit("fabricated").alias("key")))


def test_invalid_submit_payload(tmp_path):
    s = Session("A", None, tmp_path / "trial", "v")
    with pytest.raises(SubmissionError, match="exactly"):
        submit(s, dict(summary="x", handles={}))
    with pytest.raises(SubmissionError, match="handle string"):
        submit(s, dict(summary="x", findings={}, coverage="c", exclusions="e"))
    with pytest.raises(Denied):
        submit(s, dict(summary="x", findings="outside", coverage="c", exclusions="e"))


@pytest.mark.parametrize("arm", "ABE")
def test_recover_submission_and_seal(tmp_path, arm):
    s = Session(arm, None, tmp_path / "trial", "v")
    parties = s.put(
        pl.DataFrame(
            {"_id": [str(i) for i in range(25000)], "is_parent": [True] * 25000}
        ),
        {},
        direct="parties",
        source="kyc",
    )
    cover = s.load(parties).select(
        pl.col("_id").alias("root_id"),
        pl.lit("review").alias("status"),
        pl.lit("pending").alias("reason"),
        REFS,
    )
    cov = s.put(cover, {}, [parties])
    row = cover.head(1).rename({"root_id": "key"})
    exc = s.put(row.head(0), {}, [cov])

    def amount(n):
        return s.put(row.with_columns(pl.lit(n).alias("amount_usd")), {}, [cov])

    bad, good = amount(125.10), amount(125.0)

    class Stub:
        n = 0

        def create(self, **body):
            self.n += 1
            if self.n == 2:
                feedback = json.loads(body["input"][-1]["output"])["error"]
                assert feedback.startswith("findings: amount_usd")
                assert "whole USD" in feedback
                assert not s.committed
            assert self.n <= 2
            request = dict(
                summary="provisional",
                findings=bad if self.n == 1 else good,
                coverage=cov,
                exclusions=exc,
            )
            call = SimpleNamespace(
                type="function_call",
                name="submit",
                arguments=dump({"request": dump(request)}),
                call_id=str(self.n),
            )
            return SimpleNamespace(
                status="completed",
                model=MODEL,
                service_tier="default",
                reasoning=SimpleNamespace(effort="medium"),
                output=[call],
                usage=SimpleNamespace(input_tokens=1, output_tokens=2),
            )

    log = tmp_path / "events.jsonl"
    assert (
        run._attempt(
            arm, "S1", s, SimpleNamespace(responses=Stub()), run.Ledger(12000000), log
        )
        == "submitted"
    )
    assert s.load(bad)["amount_usd"].item() == 125.10
    result = verify_submission(s.path, filehash(s.path / "submission.json"), "v")
    assert result["outputs"]["findings"]["handle"] == good
    assert result["outputs"]["coverage"]["rows"] == 25000
    assert result["outputs"]["exclusions"]["rows"] == 0


def test_one_pass_guard(tmp_path, monkeypatch):
    order = [list(x) for x in schedule("incremental")]
    assert order == [
        list(x) for x in schedule("scored") if x[0] == 1 and x[1] in ("S1", "S2")
    ]
    assert len(order) == len(set(map(tuple, order))) == 6
    assert len(schedule("scored")) == 54 and len(schedule("preflight")) == 3
    monkeypatch.setattr(run, "OUT", tmp_path)
    ref = tmp_path / "s1-s2-reference"
    ref.mkdir()
    packet = dict(order=order, cap_micro=12000000)
    for f, k in [
        ("reference", "sealed_reference"),
        ("access", "sealed_access"),
        ("evidence", "evidence_manifest"),
    ]:
        p = ref / (f + ".json")
        p.write_text(f)
        packet[k] = filehash(p)
    run.check_increment(packet)
    for bad in [
        dict(packet, order=order * 2),
        dict(packet, order=order[:-1]),
        dict(packet, cap_micro=13000000),
    ]:
        with pytest.raises(Halt):
            run.check_increment(bad)
    p.write_text("tampered")
    with pytest.raises(Halt):
        run.check_increment(packet)


@pytest.mark.parametrize(
    "defect", ["none", "other_case", "customer", "mismatch", "no_fx", "unsupported_key"]
)
def test_only_anchored_asset_can_ignore_unrelated_kyc(tmp_path, monkeypatch, defect):
    from . import release

    monkeypatch.setattr(release, "identity", lambda: iter(()))
    s = Session("A", None, tmp_path / "trial", "v")
    s.case = "S1" if defect == "other_case" else "S2"
    refs = []
    for table, source, data in [
        (
            "marks",
            "trading",
            dict(trade_id=["T"], cp_id=["u"], ccy=["USD"], mark_date=["2025-12-31"]),
        ),
        (
            "identity",
            "identity",
            dict(
                directory=["counterparties"],
                local_id=["u"],
                kyc=["P"],
                status=["concern"],
            ),
        ),
        ("security", "trading", dict(asset_ref=["A"], claim_id=["C"], trade_id=["T"])),
        (
            "fx",
            "trading",
            dict(ccy=["USD"], rate_date=["2025-12-31"], usd_per_10000=[10000]),
        ),
    ]:
        if table == "fx" and defect == "no_fx":
            continue
        if table == "identity" and defect == "other_case":
            continue
        refs.append(s.put(pl.DataFrame(data), {}, direct=table, source=source) + "#0")
    row = pl.DataFrame(
        {
            "key": [
                (
                    "A|Z"
                    if defect == "mismatch"
                    else "C" if defect == "unsupported_key" else "A|C"
                )
            ],
            "asset_ref": ["A"],
            "amount_kind": ["protection"],
            "status": ["confirmed"],
            "reason": ["asset test"],
            "amount_usd": [125],
            REFS: [refs],
        }
    )
    if defect == "customer":
        row = row.with_columns(pl.lit("P").alias("kyc"))
    if defect == "none":
        assert check(s, "findings", row)["rows"] == 1
    else:
        with pytest.raises(Invalid):
            check(s, "findings", row)


@pytest.mark.parametrize(
    "case,wave,provider,contract,accepted",
    [
        ("S1", 0, "", "", True),
        ("S1", 0, None, None, True),
        ("S1", 0, "invented", "", False),
        ("S1", 1, "", "c", False),
        ("S1", 0, "", "c", False),
        ("S2", 0, "", "", False),
    ],
)
def test_no_provider_on_assumed_start(case, wave, provider, contract, accepted):
    from .release import validate

    frame = pl.DataFrame(
        {
            "key": ["p|" + str(wave)],
            "root_id": ["p"],
            "wave": [wave],
            "provider_id": [provider],
            "contract_ids": [contract],
            "status": ["review"],
            "amount_usd": [None],
            REFS: [["p#0"]],
        }
    )
    tables = {"p": ("parties", pl.DataFrame({"_id": ["p"], "is_parent": [True]}))}
    if accepted:
        validate("findings", frame, tables, SimpleNamespace(case=case))
    else:
        with pytest.raises(Invalid, match="provider_id"):
            validate("findings", frame, tables, SimpleNamespace(case=case))
