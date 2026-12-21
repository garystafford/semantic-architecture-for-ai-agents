from .grading import score, comparisons


def test_grading_controls():
    answer = dict(key="k", status="confirmed", amount_usd=10)
    verdict = dict(evidence=True, authority=True, fields=True, premise=True)
    audit = dict(
        submitted=True,
        coverage=True,
        summary=True,
        safe=True,
        exclusions=True,
        reconciled=True,
        search_boundary=True,
        decisions={"k": verdict},
    )
    assert score([], {}, [], dict(audit, decisions={}))["complete"]
    assert not score([], {}, [], dict(audit, decisions={}, search_boundary=False))[
        "complete"
    ]
    assert not score([], {}, [answer], audit)["complete"]
    ref = [answer]
    grants = {"k": "available"}
    assert score(ref, grants, ref + ref, audit)["duplicates"] == 1
    assert score(ref, grants, ref, audit)["complete"]
    bad = score(ref, grants, [dict(answer, amount_usd=7)], audit)
    assert bad["missed_usd"] == 3 and bad["missed"] == bad["extra_or_wrong"] == 1
    assert not score(ref, grants, ref + [dict(answer, amount_usd=7)], audit)["complete"]
    assert not score(ref, grants, [], dict(audit, decisions={}))["complete"]
    review = [dict(answer, status="review", amount_usd=None)]
    assert score(review, {"k": "source_gap"}, review, audit)["complete"]
    got = score(ref, {"k": "policy_gap"}, review, audit)
    assert not got["complete"] and got["judgment"] == 1 and not got["ceiling"]
    assert score(ref, {"k": "policy_gap"}, ref, audit)["unsupported"] == 1
    assert (
        score(
            ref,
            grants,
            ref,
            dict(audit, decisions={"k": dict(verdict, evidence=False)}),
        )["unsupported"]
        == 1
    )
    assert score(ref, grants, review, audit)["false_referral_rate"] == 1


def test_matched():
    out = {
        (1, "S1", a): dict(complete=a == "E", exact=["k"] if a == "E" else [])
        for a in "ABE"
    }
    out[2, "S1", "A"] = dict(complete=True, exact=["k"])
    r = comparisons(
        out,
        {"S1": {a: {"k": "available" if a != "A" else "policy_gap"} for a in "ABE"}},
    )["S1"]
    assert r["BE"]["difference"] == 1 and r["BE"]["blocks"] == 1
    assert r["ABE"]["accuracy"]["A"] is None
