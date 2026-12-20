"""Phase 1 invariants. Use original and expanded groups with the same seed."""

from collections import Counter, defaultdict
from datetime import date
from types import SimpleNamespace

import pytest

from esi.enterprise.phase1 import MONTHS, build, phase1_group, target_size
from esi.enterprise.report import active, report
from esi.enterprise.resolve import resolve
from esi.enterprise.schema import AS_OF
from esi.enterprise.store import Snapshot
from esi.enterprise.synthetic import RATES, group


def test_population_profile():
    sizes = [target_size(i) for i in range(25000) if target_size(i)]
    assert (len(sizes), min(sizes), max(sizes)) == (125, 50, 250)
    with pytest.raises(ValueError):
        build(Snapshot("bank"))
    assert phase1_group(2) == phase1_group(2)
    assert phase1_group(2, 123) != phase1_group(2)


@pytest.mark.parametrize("number", [0, 1, 2, 3, 202, 1002, 1802])
def test_extended_tree_and_records(number):
    base, profiles, original = group(number)
    data, labels, gold = phase1_group(number)
    assert data["parties"][: len(base["parties"])] == base["parties"]
    assert labels[: len(profiles)] == profiles
    assert gold["root"] == original["root"]
    assert set(original["members"]) <= set(gold["members"])
    assert data["ceilings"] == base["ceilings"]
    assert data["marks"][: len(base["marks"])] == base["marks"]
    formed = {p["_id"]: p["incorporated"] for p in data["parties"]}
    assert sum(p["is_parent"] for p in data["parties"]) == 1
    depth = {gold["root"]: 0}
    seen = {gold["root"]}
    for r in data["ownership"]:
        a, b = r["holder"], r["investee"]
        assert a in seen and b not in seen
        seen.add(b)
        assert max(formed[a], formed[b]) <= r["valid_from"] <= str(AS_OF)
        if r["valid_until"]:
            assert r["valid_from"] <= r["valid_until"] < str(AS_OF)
        if active(r) and r["right"] == "control" and a in depth:
            depth[b] = depth[a] + 1
    assert seen == set(formed)
    assert set(depth) == set(gold["members"])
    if target_size(number):
        assert len(seen) == target_size(number)
        assert max(depth.values()) >= 6
        assert len({p["jurisdiction"] for p in data["parties"]}) >= 2
    else:
        assert original == gold


def test_shared_collateral_preserves_single_count():
    data, labels, gold = phase1_group(1802)
    owner = {i: k for t, i, k, _ in labels if t == "borrowers"}
    assets = {p["pledge_id"]: p for p in data["pledges"]}
    borrowers = defaultdict(set)
    for line in data["lines"]:
        borrowers[line["pledge_id"]].add(owner[line["borrower_id"]])
    assert set(borrowers) == set(assets)
    assert max(map(len, borrowers.values())) >= 3
    scoped = [
        assets[k]
        for k, holders in borrowers.items()
        if holders.intersection(gold["members"])
    ]
    assert (
        sum(
            (r["appraised_minor"] * RATES[r["ccy"]] + 500000) // 1000000 for r in scoped
        )
        == gold["assets"]
    )


def test_monthly_valuations():
    data, _, _ = phase1_group(0)
    by_trade = defaultdict(list)
    for row in data["marks"]:
        by_trade[row["trade_id"]].append(row["mark_date"])
        assert row["exposure_minor"] >= 0
    assert len(MONTHS) == 13
    assert all(date.fromisoformat(d).weekday() < 5 for d in MONTHS)
    assert all(sorted(days) == list(MONTHS) for days in by_trade.values())
    assert Counter((r["ccy"], r["rate_date"]) for r in data["fx"]) == {
        (ccy, d): 1 for ccy in RATES for d in MONTHS
    }
    assert all(r["usd_per_10000"] == 10000 for r in data["fx"] if r["ccy"] == "USD")


def test_existing_reporting_path_uses_only_current_marks(tmp_path):
    data, _, gold = phase1_group(0)

    def read(table, field=None, values=None):
        return (r for r in reversed(data[table]) if not field or r[field] in values)

    db = SimpleNamespace(folder=tmp_path, read=read, name="fixture")
    (tmp_path / "manifest.json").write_text("{}")
    resolve(db)
    result = report(db, gold["root"], validate=True, agent=True)
    assert result["exposure_usd"]["gross_commitment_exposure"] == 322_000_000
    assert result["limit_breach_usd"] == 72_000_000
    assert result["unique_collateral_usd"] == 100_000_000


def test_source_reconciliation_detects_financial_drift():
    from scripts.verify_phase1 import reconcile

    data, labels, gold = phase1_group(1802)
    # FX is a bank-wide table emitted once by the first group.
    data["fx"] = phase1_group(0)[0]["fx"]
    marks = [
        (r["cp_id"], r["exposure_minor"], r["ccy"])
        for r in data["marks"]
        if r["mark_date"] == str(AS_OF)
    ]
    db = SimpleNamespace(
        read=lambda name: iter(data[name]),
        prefix="fixture_",
        trades=SimpleNamespace(
            query=lambda *a, **kw: SimpleNamespace(result_rows=marks)
        ),
    )
    directory = {(t, local): (k, case) for t, local, k, case in labels}
    scopes = {gold["root"]: gold["members"]}
    expected = {gold["root"]: (gold["totals"], gold["assets"], gold["limit"])}
    assert reconcile(db, directory, scopes, expected) == 1
    data["ceilings"][-1]["cap_usd"] += 1
    with pytest.raises(ValueError, match="Limit mismatch"):
        reconcile(db, directory, scopes, expected)
