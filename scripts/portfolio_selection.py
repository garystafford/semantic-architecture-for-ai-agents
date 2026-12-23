"""Find examples of requested conditions in the issued population, before invoking AI."""

from collections import Counter, defaultdict
from datetime import date
from functools import lru_cache

from scripts.credit_data import extend
from scripts.portfolio_controls import DAY, SEED


@lru_cache(None)
def examples():
    from scripts.portfolio_cohorts import join
    from scripts.portfolio_controls import book

    data, values = book()
    for i, d in enumerate(data):
        extend(d, 125 * i, SEED, bank=True)
    d = join(data)
    byreg = {r[4]: r[0] for r in d["parties"] if r[10] <= DAY}
    owners = {
        r[0]: byreg.get(r[3])
        for t in ("customers", "borrowers", "subjects", "counterparties")
        for r in d[t]
    }
    kids = defaultdict(set)
    parents = defaultdict(set)
    for _, p, s, kind, _, lo, hi, when, bad in d["edges"]:
        if kind == "control" and lo <= DAY <= hi and not bad and when[:10] <= DAY:
            kids[p].add(s)
            parents[s].add(p)
    picks = {}

    def choose(key, options):
        found = sorted(set(options) - {None})
        if found:
            picks[key] = found[0]

    def descendants(p):
        return kids[p].union(*(descendants(k) for k in kids[p]))

    def depth(k):
        return 1 + max((depth(p) for p in kids[k]), default=-1)

    choose(
        "G1.diamond",
        (k for k in values if any(len(parents[p]) > 1 for p in descendants(k))),
    )
    picks["G1.deep_chain"] = max(values, key=depth)
    choose(
        "G1.minority",
        (r[1] for r in d["edges"] if r[3] == "minority" and r[1] in values),
    )
    choose("G1.standalone", (k for k in values if not kids[k]))
    choose("G1.acquired", (r[2] for r in d["edges"] if r[0].startswith("Acq")))
    choose("G1.expired", (r[2] for r in d["edges"] if r[6] < DAY))
    for name in ("G3.universal", "G3.nonempty_universal", "G3.no_children"):
        choose(name, (k for k in values if not kids[k]))
    guarantors = {owners[r[1]] for r in d["sureties"] if r[6][:10] <= DAY <= r[5]}
    borrowers = Counter(owners[r[1]] for r in d["lines"] if r[8] <= DAY <= r[9])
    products = (
        set(borrowers)
        | guarantors
        | {owners[r[1]] for r in d["trades"] if r[5][:10] <= DAY}
    )
    choose("I1.proven_absence", set(byreg.values()) - products)
    choose("G1.no_products", (k for k in values if k not in products and kids[k]))
    choose(
        "I1.multiple_ids",
        (k for k, n in Counter(owners[r[0]] for r in d["borrowers"]).items() if n > 1),
    )
    choose(
        "I2.duplicate",
        (k for k, n in Counter(owners[r[0]] for r in d["customers"]).items() if n > 1),
    )
    ca = {r[0] for r in d["parties"] if r[3] == "CA"}
    choose("G3.same_sibling", (k for k in values if kids[k] & ca & guarantors))
    choose(
        "G3.different_sibling",
        (
            k
            for k in values
            if kids[k] & ca
            and kids[k] & guarantors
            and not descendants(k) & ca & guarantors
        ),
    )
    choose(
        "G3.grandchild",
        (k for k in values if (descendants(k) - kids[k]) & ca & guarantors),
    )
    choose("G3.both", (k for k in values if len(descendants(k) & ca & guarantors) > 1))
    choose(
        "G3.neither",
        (k for k in values if kids[k] and not descendants(k) & (ca | guarantors)),
    )
    aliases = [r[2].split("|")[0] for r in d["parties"] if r[10] <= DAY]
    unique = next(
        n
        for n in aliases
        if sum(n.casefold() in " ".join([r[1], r[2]]).casefold() for r in d["parties"])
        == 1
    )
    weights = defaultdict(list)
    for r in d["weights"]:
        if r[5] <= DAY <= r[6]:
            weights[r[1]].append(r[3])
    accounts = {r[0]: owners[r[1]] for r in d["accounts"] if r[6] <= DAY <= r[7]}
    legs = Counter(r[2] for r in d["accounts"] if r[0] in accounts)
    events = [r for r in d["postings"] if r[0] in accounts and r[2][:7] == "2025-12"]
    for key, typ in [
        ("F1.draw", "draw"),
        ("F1.reversal", "reversal"),
        ("F1.fee", "fee"),
    ]:
        choose(key, (accounts[r[0]] for r in events if r[6] == typ))
    choose("F1.no_entries", set(accounts.values()) - {accounts[r[0]] for r in events})
    choose(
        "F2.opened",
        (
            accounts[r[0]]
            for r in d["accounts"]
            if r[0] in accounts and r[6][:7] == "2025-12"
        ),
    )
    choose(
        "F2.closed",
        (
            owners[r[1]]
            for r in d["accounts"]
            if r[7] < DAY and owners[r[1]] not in accounts.values()
        ),
    )
    choose(
        "F2.branch",
        (
            accounts[r[1]]
            for r in d["branches"]
            if r[1] in accounts and r[3][:7] == "2025-12"
        ),
    )
    lines = [r for r in d["lines"] if r[8] <= DAY <= r[9]]
    for days in (0, 1, 90, 91):
        choose(
            "F3.day" + str(days),
            (
                owners[r[1]]
                for r in lines
                if (date.fromisoformat(r[6]) - date.fromisoformat(DAY)).days == days
            ),
        )
    choose("F5.multiple_accounts", (owners[r[1]] for r in lines if legs[r[2]] > 1))
    choose("F7.weighted", (owners[r[1]] for r in lines if len(weights[r[0]]) > 1))
    choose("F7.no_rule", (owners[r[1]] for r in lines if not weights[r[0]]))
    choose("F6.zero", (r[0] for r in d["marks"] if r[1] == DAY and r[3] == 0))
    choose(
        "F6.parity",
        (r[0] for r in d["marks"] if r[1] == DAY and r[2] == "USD" and r[3] > 0),
    )
    choose(
        "F6.halfway",
        (
            r[0]
            for r in d["marks"]
            if r[1] == DAY and r[2] == "USD" and r[3] % 100 == 50
        ),
    )
    choose("F6.nov30", (r[0] for r in d["marks"] if r[1] == "2025-11-30" and r[3] > 0))
    choose("F6.dec31", (r[0] for r in d["marks"] if r[1] == DAY and r[3] > 0))
    grades = defaultdict(list)
    for r in d["ratings"]:
        if r[4] <= DAY and r[5][:10] <= DAY:
            grades[owners[r[1]]].append((r[4], r[2]))
    for age in (365, 366):
        choose(
            "C2.day" + str(age),
            (
                k
                for k, v in grades.items()
                if (date.fromisoformat(DAY) - date.fromisoformat(max(v)[0])).days == age
            ),
        )
    choose("C2.boundary", (k for k, v in grades.items() if max(v)[1] == "BBB"))
    for event, left, right in [("downgrade", "BBB", "BB"), ("upgrade", "BB", "BBB")]:
        choose(
            "C2." + event,
            (
                k
                for k, v in grades.items()
                if len(v) >= 2 and [r[1] for r in sorted(v)[-2:]] == [left, right]
            ),
        )
    return picks, unique
