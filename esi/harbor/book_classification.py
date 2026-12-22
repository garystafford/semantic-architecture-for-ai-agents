"""Select facts known at close. A missing decision never becomes a negative match."""

from collections import defaultdict
from datetime import date
from itertools import chain

from .book_graph import active, known, structure
from .book_source import ensure, unique
from .source import DAY


def assignment(rows, party, policy, activity=False):
    events = [r for r in rows if r["party"] == party and active(r, policy)]
    if activity:
        events = [r for r in events if r["designation"] == "primary"]
    replaced = {r["supersedes"] for r in events if r["approved"]}
    current = [r for r in events if r["_id"] not in replaced]
    if len(current) != 1 or not current[0]["approved"]:
        return None
    if activity and (
        current[0]["scheme"] != "ISIC-5" or not current[0].get("description")
    ):
        return None
    return current[0]


def reviews(data, links, policy, audit):
    ratings = unique(data["ratings"], "review_id")
    events = unique(data["review_events"], "review_id")
    ensure(ratings.keys() == events.keys(), "Rating metadata mismatch")
    by_party = defaultdict(list)
    unresolved = []
    for ident, row in ratings.items():
        r = {**row, **events[ident]}
        ensure(
            date.fromisoformat(r["effective"]).isoformat() == r["effective"],
            "Invalid review date",
        )
        ensure(
            not r["supersedes"]
            or (
                r["supersedes"] in ratings
                and ratings[r["supersedes"]]["effective"] <= r["effective"]
                and r["supersedes"] != ident
            ),
            "Invalid supersession",
        )
        if r["effective"] > DAY or not known(r["recorded_at"], policy):
            audit.setdefault("excluded_reviews", []).append(ident)
            continue
        decision = links["subjects", r["subject_id"]]
        if decision["status"] == "matched":
            if r["supersedes"]:
                old = links["subjects", ratings[r["supersedes"]]["subject_id"]]
                ensure(
                    not old["party"] or old["party"] == decision["party"],
                    "Foreign supersession",
                )
            by_party[decision["party"]].append(r)
        else:
            unresolved.append((r, decision["candidates"]))
    audit["unresolved_reviews"] = unresolved
    return by_party, unresolved


def grade(party, by_party, unresolved, policy):
    rows = by_party[party]
    replaced = {r["supersedes"] for r in rows}
    current = [r for r in rows if r["review_id"] not in replaced]
    if not current:
        return None, "missing_review", []
    day = max(r["effective"] for r in current)
    latest = [r for r in current if r["effective"] == day]
    for r, candidates in unresolved:
        if (
            (not candidates or party in candidates)
            and r["review_id"] not in replaced
            and (
                r["effective"] >= day
                or r["supersedes"] in {v["review_id"] for v in latest}
            )
        ):
            return None, "unresolved_subject", latest
    if len(latest) != 1:
        return None, "tied_reviews", latest
    r = latest[0]
    if r["status"] != "active" or r["scale_id"] != policy["grade_scale"]:
        return None, "inactive_or_unmapped", latest
    if (date.fromisoformat(DAY) - date.fromisoformat(day)).days > policy[
        "max_age_days"
    ]:
        return None, "stale", latest
    return r["grade"], None, latest


def classify(data, catalog, pairs, links, policy, audit):
    roots, owners = structure(catalog, pairs, policy, audit)
    mapping = {
        (r["scheme"], r["code"]): r["parent"]
        for r in catalog["codes"]
        if r["release"] == policy["release"] and r["approved"] and active(r, policy)
    }
    decisions = audit["classification"] = {}
    by_party, unresolved = reviews(data, links, policy, audit)
    assignments = defaultdict(list)
    for name in ("registrations", "activities"):
        for r in catalog[name]:
            if r["party"] in roots:
                assignments[name, r["party"]].append(r)
    possible = defaultdict(list)
    for row, candidates in unresolved:
        for candidate in candidates or [None]:
            possible[candidate].append((row, candidates))
    possible[None].sort(key=lambda item: item[0]["effective"], reverse=True)
    for root in sorted(roots):
        loc = assignment(assignments["registrations", root], root, policy)
        act = assignment(assignments["activities", root], root, policy, True)
        raw, reason, selected = grade(
            root, by_party, chain(possible[None], possible[root]), policy
        )
        observed = [loc and loc["code"], act and act["code"], raw]
        tests = {}
        for field, value, scheme, target in zip(
            ("region", "sector", "rating"),
            observed,
            ("UN-M49", "ISIC-5", policy["grade_scale"]),
            ("150", "C", "below"),
            strict=True,
        ):
            mapped = mapping.get((scheme, value))
            tests[field] = {
                "code": value,
                "mapped": mapped,
                "match": None if mapped is None else mapped == target,
            }
        flags = [r["match"] for r in tests.values()]
        status = (
            "ineligible"
            if False in flags
            else "unknown"
            if None in flags
            else "eligible"
        )
        decisions[root] = {
            "status": status,
            "tests": tests,
            "registration": loc,
            "activity": act,
            "selected_reviews": selected,
            "review_issue": reason,
            "missing": [k for k, v in tests.items() if v["match"] is None],
        }
    return owners, {k: r["status"] for k, r in decisions.items()}
