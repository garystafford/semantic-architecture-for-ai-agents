import json
import sqlite3
from contextlib import closing
from types import SimpleNamespace

import pytest

from esi.enterprise.synthetic import group
from esi.linkage.book import stages
from esi.linkage.evidence import build_feeds, crosswalk
from esi.linkage.grade import save_decisions, score
from esi.linkage.stages import promote

X = ("customers", "cust")
Y = ("borrowers", "bor")
C = {
    "kyc": "parent",
    "signals": ["name_or_alias", "city", "incorporation"],
    "conflicts": [],
}
REVIEW = {X: ("stale_without_identifier", [C])}
PROOF = {X: {"certificate": "parent", "onboarding": "parent"}}
MODEL = {
    "weights": [{"name_or_alias": 10}, {"True": 2}, {"True": 2}, {"False": 0}],
    "minimum_ratio": 10000,
}


def test_no_change_to_generator_or_labels():
    records = []
    assert group(42) == group(42, observe=lambda *args: records.append(args))
    assert all(len(r) == 5 and not r[1].startswith("K") for r in records)


def test_verified_evidence_is_time_bounded(tmp_path):
    path = tmp_path / "crosswalk.db"
    build_feeds(path, 42, [])
    with closing(sqlite3.connect(path)) as db:
        db.execute("insert into registry values('GB','12','reg')")
        db.execute(
            "insert into credentials values('customers','cust','reg','2024-01-01','2025-10-30')"
        )
        db.execute(
            "insert into history values('customers','cust','GB','12','tax','2024-01-01','2026-01-01','2025-07-01')"
        )
        db.execute(
            "insert into history values('borrowers','bor','GB','12','tax','2024-01-01','2026-01-01','')"
        )
        db.commit()
    master = {"parent": {"jurisdiction": "GB", "registration": "12", "tax_id": "tax"}}
    assert crosswalk(path, master, {X, Y}) == {Y: {"onboarding": "parent"}}


@pytest.mark.parametrize("stage", [1, 2, 3, 4])
def test_conflict_and_ambiguity_veto(stage):
    def resolve(reviews):
        return promote(stage, reviews, {}, PROOF, MODEL, {X: {Y}}, {Y: "parent"})

    assert resolve(REVIEW)[X][0] == "parent"
    assert not resolve({X: ("contradictory_evidence", [C])})
    assert not resolve({X: ("stale_without_identifier", [{**C, "conflicts": ["tax"]}])})
    assert not resolve({X: ("ambiguous", [C, {**C, "kyc": "other"}])})


def test_all_servicing_endpoints_must_agree():
    for alternate in ("wrong", None):
        assert not promote(
            4,
            REVIEW,
            {},
            {},
            MODEL,
            {X: {Y, "other"}},
            {Y: "parent", "other": alternate},
        )


def test_weak_likelihood_not_accepted():
    assert not promote(3, REVIEW, {}, {}, {**MODEL, "minimum_ratio": 1e12}, {}, {})


def test_policy_keeps_open_identity_and_suppresses_material_cases():
    def aggregate(_links, _roots):
        return {}, {}, {}, set(), {"parent"}

    for material in (set(), {X}):
        book = SimpleNamespace(neighbors={}, material=material, aggregate=aggregate)
        cases = list(
            stages(
                book,
                {"parent": "parent"},
                {X: None},
                {X: ("ambiguous", [C])},
                {},
                {},
                MODEL,
            )
        )
        assert all("parent" in r[3] for r in cases)
        assert "parent" in cases[4][4]
        assert bool(cases[5][4]) == bool(material)


def test_grader_catches_bad_links_and_wrong_amounts(tmp_path):
    variants = [
        (
            i,
            {X: ("parent", "err")} if i == 1 else {},
            1,
            {},
            set(),
            {"parent": [1, 0, 2, 3]},
            {"parent": 1},
            {"parent": 5},
        )
        for i in range(6)
    ]
    save_decisions(tmp_path, variants, {"parent": "parent"})
    expected = {"parent": {"totals": [1, 0, 2, 3], "assets": 1, "limit": 5}}
    rows = score(tmp_path, {X: None}, REVIEW, {X: None}, expected)
    assert rows[0]["safe"] and rows[1]["false_links"] == 1 and not rows[1]["safe"]
    expected["parent"]["assets"] = 9
    other = tmp_path / "wrong"
    other.mkdir()
    save_decisions(other, variants, {"parent": "parent"})
    rows = score(other, {X: None}, REVIEW, {X: "parent"}, expected)
    assert all(r["wrong_reports"] == 1 for r in rows)
    assert (
        len(
            [
                json.loads(line)
                for line in (other / "failures.jsonl").read_text().splitlines()
            ]
        )
        == 6
    )
