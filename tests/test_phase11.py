"""Phase 1.1 safety and financial regression tests. No model or Docker required."""

from collections import defaultdict
from copy import deepcopy
import json
from random import Random
import sqlite3
from types import SimpleNamespace

import pytest

from esi.enterprise.phase1 import phase1_group
from esi.enterprise.phase11 import (
    build,
    calibrated_group,
    controlled,
    finance,
    ledger,
    curve,
    RANK,
    UTILIZATION,
    CREDIT,
)
from esi.enterprise.report import decisions
from esi.enterprise.resolve import Resolver
from esi.enterprise.review11 import eligible, evidence, separate_reviews
from esi.enterprise.store import Snapshot
from scripts.verify_phase11 import check_report


@pytest.mark.parametrize("name", ["bank", "phase1", "pilot", "holdout"])
def test_protected(name):
    with pytest.raises(ValueError, match="fresh snapshot"):
        build(Snapshot(name))


def test_deterministic_and_keeps_original_anchors():
    for n in [0, 1]:
        assert calibrated_group(n) == (*phase1_group(n), [])
    assert calibrated_group(2) == calibrated_group(2)
    assert calibrated_group(2, 43) != calibrated_group(2)


def test_ownership_cutoff_and_benchmarks():
    data, _, gold, _ = calibrated_group(1802)
    assert controlled(data, gold["root"], "2025-12-31") == set(gold["members"])
    assert controlled(data, gold["root"], "1900-01-01") == {gold["root"]}
    for u, expected in zip(RANK, CREDIT):
        assert curve(u, CREDIT, True) == pytest.approx(expected)
    assert curve(0.5, UTILIZATION) == pytest.approx(0.47)
    assert len(data["parties"]) == 250


def test_approval_does_not_consume_exposure_or_future_ratings():
    rows, links, g = phase1_group(1802)
    other, g2 = deepcopy(rows), deepcopy(g)
    for r in other["lines"]:
        r["committed_minor"] *= 91
    for r in other["accounts"]:
        r["closing_minor"] *= 7
    for r in other["marks"]:
        r["exposure_minor"] = 1
    for r in other["sureties"]:
        r["face_minor"] = 0
    for r in other["ratings"]:
        if r["effective"] > "2025-07-01":
            r["grade"] = "CCC"
    g2["totals"] = [0] * 4
    finance(rows, links, g, Random(8))
    finance(other, links, g2, Random(8))
    assert rows["ceilings"] == other["ceilings"]
    assert g == g2
    assert rows["ceilings"][0]["valid_until"] < rows["ceilings"][1]["valid_from"]


def test_repaid_and_active_ledger():
    d, _, _, _ = calibrated_group(1802)
    assert any(a["closing_minor"] == 0 for a in d["accounts"])
    for a in d["accounts"]:
        entries = list(ledger(a, 42))
        assert len(entries) == a["entry_count"]
        assert sum(e[-1] for e in entries) == a["closing_minor"]
        assert str(entries[0][2]) >= a["opened"]


def test_history_requires_compatible_identifiers_and_dates():
    rows, links, _, cases = calibrated_group(1802)
    resolver = Resolver(rows["parties"])
    identities = {t + ":" + i: k for t, i, k, _ in links}
    record = next(
        r
        for r in cases
        if len(r["events"]) == 2 and r["events"][-1]["action"] == "document_check"
    )
    k = identities[record["_id"]]
    assert evidence(record, k, resolver)
    for field, value in [
        ("date", "2026-01-01"),
        ("date", "2023-01-01"),
        ("registration", "unknown"),
        ("tax", "wrong"),
        ("action", "pending"),
    ]:
        changed = deepcopy(record)
        changed["events"][-1][field] = value
        assert not evidence(changed, k, resolver)
    resolver.blocks["tax", resolver.master[k][3]].add("another")
    assert not evidence(record, k, resolver)


def test_competing_identifiers_not_overridden_by_documents():
    exact = dict(
        score=77, signals=["name_or_alias", "city", "incorporation"], conflicts=[]
    )
    weak = dict(
        score=47, signals=["possible_rename", "city", "incorporation"], conflicts=[]
    )
    assert eligible("stale_without_identifier", [exact, weak])
    for alt in [
        exact,
        dict(weak, signals=["registration"]),
        dict(weak, conflicts=["tax"]),
        dict(weak, score=64),
    ]:
        assert not eligible("stale_without_identifier", [exact, alt])
    for reason in ["contradictory_evidence", "ambiguous"]:
        assert not eligible(reason, [exact])
    assert not eligible("insufficient_support", [dict(exact, conflicts=["tax"])])


def test_pending_review_references():
    tables = defaultdict(
        list,
        lines=[{"borrower_id": "loan"}],
        accounts=[{"cif": "acct"}],
        sureties=[{"obligor": "expired", "expires": "2025-01-01"}],
        ceilings=[
            {
                "subject_id": "limit",
                "valid_from": "2025-04-04",
                "valid_until": "2026-04-04",
            }
        ],
        ratings=[{"subject_id": "rated", "effective": "2024-03-26"}],
        marks=[{"cp_id": "trade"}],
    )
    db = SimpleNamespace(read=lambda t, k, ids: (r for r in tables[t] if r[k] in ids))
    pending = [
        dict(directory=t, local_id=i)
        for t, i in [
            ("borrowers", "loan"),
            ("borrowers", "expired"),
            ("borrowers", "unused"),
            ("customers", "acct"),
            ("subjects", "limit"),
            ("subjects", "rated"),
            ("counterparties", "trade"),
        ]
    ]
    issues, notes = separate_reviews(db, pending)
    assert {r["local_id"] for r in notes} == {"unused", "expired"}
    assert len(issues) == 5


def test_cannot_substitute_resolution(tmp_path):
    db = SimpleNamespace(folder=tmp_path, name="phase11")
    (tmp_path / "manifest.json").write_text(json.dumps({"profile": "phase11-v1"}))
    with sqlite3.connect(tmp_path / "resolution.sqlite") as idx:
        idx.executescript(
            "CREATE TABLE policy(profile,snapshot,revision); INSERT INTO policy VALUES ('phase11-v1','other',2);"
        )
    with pytest.raises(ValueError, match="differ"):
        decisions(db, set())


def test_verifier_rejects_financial_drift_and_incorrect_release():
    g = dict(members=["a"], totals=[10, 20, 30, 40], limit=80, assets=1)
    r = dict(
        members=["a"],
        assets=1,
        limit=80,
        breach=20,
        exception_count=0,
        status="resolved_scope",
        totals=dict(
            drawn=10,
            undrawn=20,
            derivatives=30,
            guarantees=40,
            gross_commitment_exposure=100,
        ),
    )
    check_report(r, g)
    for change in [
        dict(breach=21),
        dict(members=[]),
        dict(limit=1),
        dict(assets=2),
        dict(status="graph_rejected_missing_limit"),
        dict(status="incomplete_review_required"),
    ]:
        with pytest.raises(ValueError):
            check_report({**r, **change}, g)


def test_all_candidates_removed_when_a_weak_rival_is_eliminated():
    from esi.enterprise.review11 import apply_history, check_queue

    rows, links, _, cases = calibrated_group(1802)
    resolver = Resolver(rows["parties"])
    identities = {t + ":" + i: k for t, i, k, _ in links}
    case = next(
        r
        for r in cases
        if len(r["events"]) == 2 and r["events"][-1]["action"] == "document_check"
    )
    k = identities[case["_id"]]
    table, local = case["_id"].split(":")
    exact = dict(
        kyc=k,
        score=77,
        signals=["name_or_alias", "city", "incorporation"],
        conflicts=[],
    )
    weak = dict(
        kyc="rival",
        score=47,
        signals=["possible_rename", "city", "incorporation"],
        conflicts=[],
    )
    files = SimpleNamespace(count_documents=lambda _: 1, find=lambda _: [case])
    db = SimpleNamespace(
        name="test", prefix="", kyc={"identity_history": files}, read=lambda _: []
    )
    with sqlite3.connect(":memory:") as idx:
        idx.executescript(
            "CREATE TABLE decisions(directory,local_id,status,kyc,reason,candidates); CREATE TABLE concerns(kyc,directory,local_id);"
        )
        idx.execute(
            "INSERT INTO decisions VALUES (?,?,?,?,?,?)",
            (
                table,
                local,
                "review",
                None,
                "stale_without_identifier",
                json.dumps([exact, weak]),
            ),
        )
        idx.executemany(
            "INSERT INTO concerns VALUES (?,?,?)",
            [(k, table, local), ("rival", table, local)],
        )
        check_queue(idx)
        apply_history(db, idx, resolver, 1)
        assert idx.execute("SELECT status,kyc FROM decisions").fetchone() == (
            "matched",
            k,
        )
        assert idx.execute("SELECT COUNT(*) FROM concerns").fetchone() == (0,)
        idx.execute("INSERT INTO concerns VALUES (?,?,?)", ("rival", table, local))
        with pytest.raises(ValueError, match="Stale candidate"):
            check_queue(idx)
