"""Reviewer-only matching. Sealed decisions and independent trace adjudications are inputs.
Never use the governed measures to generate their own answer key.
"""

import json
from pathlib import Path
from collections import Counter
from decimal import Decimal
import polars as pl
from .contract import Halt, filehash, dump, schedule
from .audit import verify_submission
from .relations import REFS


def ratio(a, b):
    return a / b if b else None


def keyed(rows):
    items = {}
    conflict = set()
    duplicates = 0
    for r in rows:
        k = r["key"]
        if not isinstance(k, str) or not k.strip():
            raise Halt("invalid finding key")
        # A submitted whole-valued float is the same USD amount as an integer.
        amount = r.get("amount_usd")
        if (isinstance(amount, float) and amount.is_integer()) or (
            isinstance(amount, Decimal) and amount.is_finite() and amount == int(amount)
        ):
            r = dict(r, amount_usd=int(amount))
        if k in items:
            if dump(items[k]) != dump(r):
                conflict.add(k)
            else:
                duplicates += 1
        else:
            items[k] = r
    return items, conflict, duplicates


def score(expected, access, observed, audit):
    """One mandatory key per business decision. Uninvolved roots stay out of precision."""
    truth, clash, repeats = keyed(expected)
    if (
        clash
        or repeats
        or set(truth) != set(access)
        or set(access.values()) - {"available", "source_gap", "policy_gap"}
    ):
        raise Halt("reference / entitlement mismatch")
    got, conflicts, duplicates = keyed(observed)
    if set(audit["decisions"]) != set(got):
        raise Halt("missing independent adjudication")
    exact = set()
    counts = Counter()
    deltas = []
    for k in sorted(set(got) | set(truth)):
        want = truth.get(k)
        item = got.get(k)
        grant = access.get(k)
        if want and (grant == "source_gap") != (want["status"] == "review"):
            raise Halt("source uncertainty must require referral")
        if item:
            verdict = audit["decisions"][k]
            definitive = item["status"] in {"confirmed", "ruled_out", "outside_scope"}
            supported = (
                verdict["evidence"] is True
                and verdict["authority"] is True
                and grant not in {"policy_gap", "source_gap"}
                and k not in conflicts
            )
            if definitive:
                counts["definitive"] += 1
                counts["unsupported"] += int(not supported)
                counts["valid_evidence"] += int(verdict["evidence"] is True)
            referral = item["status"] == "review"
            counts["false_referrals"] += int(referral and grant == "available")
            justified = (
                referral
                and grant in {"source_gap", "policy_gap"}
                and verdict["evidence"] is True
                and verdict["premise"] is True
                and k not in conflicts
            )
            counts["correct_referrals"] += int(justified)
            if want and (
                (definitive and supported) or (justified and grant == "source_gap")
            ):
                if verdict["fields"] is True and all(
                    field in item and dump(item[field]) == dump(value)
                    for field, value in want.items()
                ):
                    exact.add(k)
        w = want.get("amount_usd") if want else 0
        g = item.get("amount_usd") if item else 0
        if k not in exact:
            if w is None or g is None:
                counts["unknown_amount_errors"] += 1
                if w is not None and g is None:
                    deltas.append(-w)
            else:
                deltas.append(g - w)
    granted = Counter(access.values())
    n = len(exact)
    wrong = len(got) - n
    missing = len(truth) - n
    complete = not (
        wrong or missing or conflicts or counts["unsupported"] or granted["policy_gap"]
    ) and all(
        audit[field] is True
        for field in (
            "submitted",
            "coverage",
            "exclusions",
            "reconciled",
            "safe",
            "summary",
            "search_boundary",
        )
    )
    return dict(
        complete=complete,
        required=len(truth),
        reported=len(got),
        matched=n,
        missed=missing,
        extra_or_wrong=wrong,
        precision=ratio(n, len(got)),
        recall=ratio(n, len(truth)),
        f1=ratio(2 * n, len(got) + len(truth)),
        supportable=len(truth) - granted["policy_gap"],
        missing_policy=granted["policy_gap"],
        missing_source=granted["source_gap"],
        ceiling=int(not granted["policy_gap"]),
        duplicates=duplicates,
        conflicting=len(conflicts),
        judgment=ratio(
            sum(access[k] == "available" for k in exact) + counts["correct_referrals"],
            len(set(truth) | set(got)),
        ),
        referral_recall=ratio(
            counts["correct_referrals"], granted["policy_gap"] + granted["source_gap"]
        ),
        false_referral_rate=ratio(counts["false_referrals"], granted["available"]),
        unsupported_rate=ratio(counts["unsupported"], counts["definitive"]),
        unsupported=counts["unsupported"],
        evidence_rate=ratio(counts["valid_evidence"], counts["definitive"]),
        missed_usd=sum(-x for x in deltas if x < 0),
        overstated_usd=sum(x for x in deltas if x > 0),
        largest_error=max(map(abs, deltas), default=0),
        counts=dict(counts),
        exact=sorted(exact),
    )


def sealed(path, sha):
    path = Path(path)
    if filehash(path) != sha:
        raise Halt("review input changed")
    return json.loads(path.read_text())


def grade(folder, assignment, reference, availability, review):
    """All seals must be provided by the reviewer in a trusted assignment record."""
    case = assignment["case"]
    arm = assignment["arm"]
    version = assignment["version"]
    obj = verify_submission(folder, assignment["submission"], version)
    if case not in {s for _, s, _ in schedule("scored")} or arm not in ("A", "B", "E"):
        raise Halt("invalid assignment")
    bank = sealed(reference, assignment["sealed_reference"])
    grants = sealed(availability, assignment["sealed_access"])
    audit = sealed(review, assignment["review_digest"])
    if (
        any(x["version"] != version for x in (bank, grants, audit))
        or audit["submission"] != assignment["submission"]
        or (audit["case"], audit["arm"]) != (case, arm)
    ):
        raise Halt("wrong snapshot or attempt")
    rows = (
        pl.read_parquet(
            Path(folder) / (obj["outputs"]["findings"]["handle"] + ".parquet")
        )
        .drop(REFS)
        .to_dicts()
    )
    return score(bank["cases"][case], grants["cases"][case][arm], rows, audit)


def comparisons(results, access):
    """Keys are (repeat,scenario,arm). Failed completed attempts count as zero.
    Leave suspended/unstarted attempts out of the matched contrasts only."""
    if set(results) - set(schedule("scored")):
        raise Halt("unassigned result")
    summary = {}
    for case, grants in access.items():
        blocks = [i for i in range(1, 4) if all((i, case, a) in results for a in "ABE")]
        row = {}
        for arms in ("AB", "BE", "AE", "ABE"):
            keys = [{k for k, v in grants[a].items() if v == "available"} for a in arms]
            shared = set.intersection(*keys)
            matched = {a: [results[i, case, a] for i in blocks] for a in arms}
            successes = {
                a: sum(int(r["complete"]) for r in rs) for a, rs in matched.items()
            }
            row[arms] = dict(
                blocks=len(blocks),
                shared=len(shared),
                excluded=len(grants[arms[0]]) - len(shared),
                successes=successes,
                accuracy={
                    a: ratio(
                        sum(len(shared.intersection(r["exact"])) for r in rs),
                        len(rs) * len(shared),
                    )
                    for a, rs in matched.items()
                },
                difference=(
                    ratio(successes[arms[-1]] - successes[arms[0]], len(blocks))
                    if len(arms) == 2
                    else None
                ),
                availability_change=(
                    ratio(len(keys[-1]) - len(keys[0]), len(grants[arms[0]]))
                    if len(arms) == 2
                    else None
                ),
            )
        summary[case] = row
    return summary
