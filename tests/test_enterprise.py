"""End-to-end enterprise projections and decision boundaries, without Docker."""

import os
from collections import defaultdict
from copy import deepcopy
from types import SimpleNamespace

import pytest

from esi.enterprise.report import EnterpriseBank, report
from esi.enterprise.resolve import Resolver, resolve
from esi.enterprise.schema import PARTIES
from esi.enterprise.store import Snapshot
from esi.enterprise.synthetic import group, postings


@pytest.fixture
def snapshot(tmp_path):
    tables = defaultdict(list)
    for n in range(4):
        projected, _, _ = group(n)
        for table, rows in projected.items():
            tables[table].extend(rows)

    def read(table, field=None, values=None):
        return (r for r in reversed(tables[table]) if not field or r[field] in values)

    db = SimpleNamespace(tables=tables, read=read, folder=tmp_path, name="fixture")
    (tmp_path / "manifest.json").write_text("{}")
    resolve(db)
    return db


def test_scoped_registration_and_duplicate_profiles(snapshot):
    master = snapshot.tables["parties"]
    resolver = Resolver(reversed(master))
    assert master[0]["registration"] == master[8]["registration"]
    assert master[0]["jurisdiction"] != master[8]["jurisdiction"]
    for row in snapshot.tables["customers"][:2]:
        assert resolver.match("customers", row)[:2] == ("matched", master[0]["_id"])
    result = report(snapshot, master[0]["_id"], 30, validate=True)
    assert result["status"] == "resolved_scope"
    assert len(result["member_ids"]) == 5
    assert result["exposure_usd"] == {
        "drawn": 184200000,
        "undrawn": 72600000,
        "derivatives": 38400000,
        "guarantees": 26800000,
        "gross_commitment_exposure": 322000000,
    }
    assert result["stressed_collateral_usd"] == 70_000_000
    assert result["limit_breach_usd"] == 72_000_000
    assert master[3]["_id"] not in result["member_ids"]
    assert master[6]["_id"] not in result["member_ids"]
    assert master[7]["_id"] not in result["member_ids"]
    assert result["ratings"][master[2]["_id"]]["stale"]


def test_conflict_changes_downstream_decision(snapshot):
    root = snapshot.tables["parties"][0]["_id"]
    snapshot.tables["subjects"][0]["tax_id"] = snapshot.tables["parties"][1]["tax_id"]
    resolve(snapshot)
    result = report(snapshot, root)
    assert "exposure_usd" not in result
    assert result["status"] == "incomplete_review_required"
    assert result["limit_breach_usd"] is None
    assert any(e["reason"] == "contradictory_evidence" for e in result["exceptions"])


def test_lookalikes_and_no_match(snapshot):
    m = Resolver(snapshot.tables["parties"])
    row = next(
        r
        for r in snapshot.tables["subjects"]
        if r["rated_name"] == "MARINER DISTRIBUTION"
    )
    status, kyc, reason, ranked = m.match("subjects", row)
    assert (status, kyc, reason) == ("review", None, "ambiguous")
    assert len(ranked) >= 2 and ranked[0]["score"] == ranked[1]["score"]
    assert (
        m.match("subjects", {**row, "rated_name": "Former unknown party"})[0]
        == "unmatched"
    )


def test_stale_and_name_only_records(snapshot):
    m = Resolver(snapshot.tables["parties"])
    row = snapshot.tables["customers"][0]
    assert (
        m.match("customers", {**row, "updated_on": "2020-01-01"})[2]
        == "stale_without_identifier"
    )
    assert (
        m.match("customers", {**row, "formed_on": "", "postal_code": ""})[0] == "review"
    )


def test_disputed_servicing_link_and_duplicate_mark(snapshot):
    root = snapshot.tables["parties"][0]["_id"]
    snapshot.tables["accounts"][0]["cif"] = "UNMAPPED"
    result = report(snapshot, root)
    assert result["limit_breach_usd"] is None
    assert result["matched_subtotal_usd"]["gross_commitment_exposure"] < 322_000_000
    snapshot.tables["marks"].append(deepcopy(snapshot.tables["marks"][1]))
    with pytest.raises(ValueError, match="Duplicate valuation"):
        report(snapshot, root)


def test_reproducibility_and_separation():
    assert group(3, 17) == group(3, 17)
    assert group(3, 17) != group(3, 18)
    rows, _, _ = group(0)
    master = {r["_id"] for r in rows["parties"]}
    for table in PARTIES:
        for row in rows[table]:
            assert not master.intersection(row.values())
    for a in rows["accounts"]:
        tx = list(postings(a, 42))
        assert len(tx) == a["entry_count"]
        assert sum(r[3] for r in tx) == a["closing_minor"]
        assert all(a["opened"] <= r[2].isoformat() <= "2025-12-31" for r in tx)


def test_snapshot_name_is_restricted():
    with pytest.raises(ValueError):
        Snapshot("../unsafe")


@pytest.mark.skipif(
    os.environ.get("ESI_TEST_ENTERPRISE") != "1", reason="requires seeded bank snapshot"
)
def test_live_entity_lookup():
    bank = EnterpriseBank()
    matches = bank.find("Meridian Global Holdings")
    assert {"IE", "GB"} <= {r["country"] for r in matches}
    key = next(
        r["entity_id"] for r in matches if r["name"] == "Meridian Global Holdings"
    )
    assert bank.analyze(key, 30, True)["limit_breach_usd"] == 72_000_000
    assert (
        bank.by_name("Meridian Global Holdings Ltd")["status"]
        == "incomplete_review_required"
    )


def test_demo_preserves_source_context(snapshot):
    from demo.refresh import extract

    demo = extract(snapshot)
    refs = demo["records"]
    assert len(refs) == 98
    assert len({(r["system"], r["source_id"]) for r in refs}) == 95
    facilities = {r["facility_id"]: r for r in refs if r["type"] == "Facility"}
    assert len(facilities) == 8
    accounts = [r for r in refs if r["type"] == "Account"]
    assert len(accounts) == 12
    for account in accounts:
        line = facilities[account["facility_id"]]
        assert account["servicing_ref"] == line["servicing_ref"]
        assert account["currency"] == line["currency"]
    instruments = [
        r for r in refs if r["type"] in ("Facility", "Derivative", "Guarantee")
    ]
    assert len(instruments) == 42
    assert sum(r["value_usd"] for r in instruments) == 322_000_000
    assert all(r["fx_date"] == demo["date"] for r in instruments)
    assert all(
        abs(float(r["original_amount"]) * r["usd_per_unit"] - r["value_usd"]) < 1
        for r in instruments
    )
    assert sum(demo["collateral"].values()) == 100_000_000
    assert sum(bool(r.get("shared")) for r in refs) == 5
    assert {r["company"] for r in refs if r.get("stale")} == {
        "Meridian Freight Services",
        "Meridian Components",
    }
    assert {r["relationship"] for r in refs if r["type"] == "Ownership"} == {
        "Direct control",
        "Minority interest",
    }


def test_agent_enterprise_breakdown(snapshot):
    root = snapshot.tables["parties"][0]["_id"]
    result = report(snapshot, root, validate=True, agent=True)
    rows = result["by_company"]
    assert len(rows) == 5
    assert sum(r["total_usd"] for r in rows) == 322_000_000
    assert sorted(r["total_usd"] for r in rows if r["control"] == "indirect") == [
        27_000_000,
        50_000_000,
    ]
    assert result["indirect_usage_usd"] == 77_000_000
    assert len(result["control_sources"]) == 4
    assert all(edge["source_id"] for edge in result["control_sources"])
    assert any(r["rating"] and r["rating"]["stale"] for r in rows)
    assert "identity_links" not in result
