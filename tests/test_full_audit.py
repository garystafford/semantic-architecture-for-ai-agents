"""Control totals alone cannot detect an incorrectly attributed instrument."""

import gzip

import pytest

from esi.harbor.full_source import fingerprint, hashed
from esi.harbor.source import DAY, canonical, sha
from scripts.full_audit import trace


def test_equal_aggregates_cannot_hide_wrong_allocations(tmp_path):
    path = tmp_path / "stream.jsonl.gz"

    def contribution(key, amount, party):
        return [
            "contribution",
            {
                "table": "marks",
                "instrument": key,
                "components": {"derivatives": amount},
                "party": party,
                "root": "A",
                "classification": "eligible",
                "as_of": DAY,
            },
        ]

    event = {
        "evidence": path.name,
        "parties": 2,
        "quarantined": [],
        "identities": {},
        "native": [{"table": "sample_ratings", "fingerprint": {"count": 0}}],
        "output": {"known_usd": {"eligible": 30}, "root_counts": {"eligible": 1}},
    }
    control = {
        "book_usd": 30,
        "active": {"accounts": 0},
        "instrument_digest": fingerprint(
            [
                hashed(["marks", key, {"derivatives": amount}, party])
                for key, amount, party in [("t1", 10, "A"), ("t2", 20, "B")]
            ]
        ),
    }

    def check(first, second):
        with gzip.open(path, "wt") as f:
            for record in [
                ["paths", ["A", {"A": [[]], "B": [["e"]]}]],
                [
                    "classification",
                    [
                        "A",
                        {
                            "registration": {"code": "GB"},
                            "activity": {"code": "28"},
                            "review_issue": None,
                            "selected_reviews": [
                                {
                                    "grade": "BB",
                                    "effective": "2024-12-31",
                                    "status": "active",
                                }
                            ],
                            "status": "eligible",
                        },
                    ],
                ],
                first,
                second,
            ]:
                print(canonical(record), file=f)
        event["evidence_sha256"] = sha(path)
        return trace(tmp_path, event, control)

    assert check(contribution("t1", 10, "A"), contribution("t2", 20, "B"))[
        "known_usd"
    ] == {"eligible": 30}
    with pytest.raises(ValueError, match="per-instrument"):
        check(contribution("t1", 10, "B"), contribution("t2", 20, "A"))
    with pytest.raises(ValueError, match="per-instrument"):
        check(contribution("t1", 15, "A"), contribution("t2", 15, "B"))
