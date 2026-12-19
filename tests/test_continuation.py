import json
from collections import Counter

import pytest

from esi.linkage.adjudicate import Resolver, history_valid, load_records, score_sources
from esi.linkage.grade import save_decisions
from esi.linkage.validation import evaluate, reports

X = ("customers", "abc")
P = {
    "jurisdiction": "IE",
    "registration": "123",
    "tax_id": "IE9",
    "incorporated": "1980-01-01",
    "legal_name": "Elm Ltd",
    "address": {"city": "Cork"},
    "aliases": ["Old Elm"],
    "kyc_review": "2025-09-01",
}
BEST = {
    "kyc": "A",
    "conflicts": ["tax"],
    "signals": ["name_or_alias", "incorporation", "city", "registration"],
}
RIVAL = {"kyc": "B", "signals": ["tax"]}
HISTORY = [
    "IE",
    "123",
    "IE9",
    "Old Elm",
    "2020-01-01",
    "2023-07-01",
    "123",
    "Elm Ltd",
    "rename",
    "2026-01-01",
    "",
]
WEIGHTS = {
    t: {"registration": {"odds": 15}, "tax": {"odds": 20}}
    for t in ("customers", "subjects", "borrowers")
}
REASON = "contradictory_evidence"


def choose(
    s, proof=None, filing=False, hist=None, ranked=None, reason=REASON, support=None
):
    ctx = (
        {X: ("2025-01-01", "elm")},
        {"A": support or {}},
        Counter({("registration", "IE", "123"): 1}),
    )
    resolver = Resolver(
        {"A": P},
        ctx,
        WEIGHTS,
        {},
        {},
        {X: proof or {}},
        {"A"} if filing else set(),
        {X: hist} if hist else {},
    )
    return resolver.decide(s, X, reason, ranked or [BEST, RIVAL])


def test_filing_alone_cannot_clear_assigned_tax():
    assert choose(6, filing=True) is None
    assert choose(6, filing=True, ranked=[BEST])[0] == "A"
    assert choose(6, proof={"certificate": "A"})[0] == "A"
    assert choose(6, proof={"certificate": "A", "onboarding": "B"}) is None
    assert choose(6, proof={"certificate": "B"}) is None


@pytest.mark.parametrize("s", [6, 7, 8])
def test_veto(s):
    opts = {
        "proof": {"certificate": "A", "onboarding": "A"},
        "filing": True,
        "hist": HISTORY,
        "support": {"subjects": {"tax": "Q"}},
    }
    assert choose(s, **opts)[0] == "A"
    assert not choose(s, reason="ambiguous", **opts)
    assert not choose(
        s, ranked=[BEST, dict(RIVAL, signals=["tax", "incorporation"])], **opts
    )
    assert not choose(s, ranked=[dict(BEST, conflicts=["tax", "jurisdiction"])], **opts)


@pytest.mark.parametrize(
    ("field", "bad"),
    [
        (0, "GB"),
        (2, "IE7"),
        (3, "Other"),
        (4, "2025-03-01"),
        (5, "2027-01-01"),
        (6, "922"),
        (8, "successor"),
        (8, "reassigned"),
        (9, "2025-05-01"),
        (10, "2025-06-01"),
    ],
)
def test_archives(field, bad):
    assert choose(7, hist=HISTORY)[0] == "A"
    record = HISTORY.copy()
    record[field] = bad
    assert not choose(7, hist=record)
    assert not choose(8, hist=record, filing=True, support={"borrowers": {"tax": "Q"}})


def test_renumber_and_refresh():
    new = HISTORY.copy()
    new[1], new[3], new[8] = "098", "Elm Ltd", "renumber"
    assert history_valid(new, P, "2022-01-01")
    assert not history_valid(HISTORY, P, "2019-01-01")
    candidate = dict(
        BEST, conflicts=[], signals=["incorporation", "name_or_alias", "city"]
    )
    assert (
        choose(7, ranked=[candidate], reason="stale_without_identifier")[1]["rule"]
        == "kyc_refresh"
    )


def test_anchors():
    assert not choose(8, filing=True, support={"customers": {"tax": "C"}})
    assert not choose(8, filing=True, support={"subjects": {"registration": "S"}})
    assert not choose(8, support={"subjects": {"tax": "S"}})
    assert choose(8, filing=True, support={"subjects": {"tax": "S"}})[0] == "A"
    other = {"subjects": {"tax": "1", "registration": "1"}}
    assert not score_sources(X, None, other, WEIGHTS)
    other["borrowers"] = {"registration": "2"}
    assert score_sources(X, None, other, WEIGHTS)
    low = {t: {"registration": {"odds": 2}, "tax": {"odds": 3}} for t in WEIGHTS}
    assert not score_sources(X, None, other, low)


def test_distinguish_expired_and_duplicate_filings(tmp_path):
    entry = [
        "filing",
        "IE",
        "123",
        "IE9",
        "Elm Ltd",
        "1980-01-01",
        "Cork",
        "2025-01-01",
        "2026-01-01",
    ]
    f = tmp_path / "data"
    for records, expected in [
        ([entry], {"A"}),
        ([entry, entry], set()),
        ([entry[:-1] + ["2025-02-01"]], set()),
    ]:
        f.write_text("".join(json.dumps(r) + "\n" for r in records))
        assert load_records(f, {"A": P})[0] == expected


def test_new_false_link_and_wrong_exposure(tmp_path):
    prior = tmp_path / "old"
    prior.mkdir()
    outcome = lambda s, changes, queue, blocked: (
        s,
        changes,
        1,
        queue,
        blocked,
        {"A": [1, 2, 3, 4]},
        {"A": 8},
        {"A": 9},
    )
    save_decisions(prior, [outcome(5, {}, {"A": 1}, {"A"})], {"A": "A"})
    save_decisions(
        tmp_path,
        [
            outcome(s, {X: ("A", {"rule": "error"})} if s == 6 else {}, {}, set())
            for s in (6, 7, 8)
        ],
        {"A": "A"},
    )
    er5 = {
        "matched": 0,
        "reviews": 1,
        "false_links": 0,
        "identity_review": 1,
        "exposure_blocked": 1,
        "wrong_reports": 0,
    }
    groups = {"A": {"totals": [1, 2, 3, 4], "assets": 7, "limit": 9}}
    rows = evaluate(
        tmp_path,
        prior,
        er5,
        {X: None},
        {X: (REASON, [BEST])},
        {"A": "A"},
        {X: None},
        groups,
        {X},
    )
    assert rows[0]["safe"] and all(
        not r["safe"] and r["new_errors"] == 1 and r["wrong_reports"] == 1
        for r in rows[1:]
    )
    with pytest.raises(ValueError, match="material"):
        reports(tmp_path / "ER8.csv", groups, Counter(), {"A"})
