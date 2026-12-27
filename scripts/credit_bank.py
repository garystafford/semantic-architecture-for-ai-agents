"""Corporate demo source generation. No model, service, expected answers or closing balances."""

from collections import defaultdict

from harbor.contract import OPEN, RATES, START, amount, dateplus, digest, stamp
from scripts.generate_sources import CLOSES

BANK = "h16v5port2"
BUNDLE = "credit2_portfolio2"

# Legal names in the synthetic source directory, keyed by stable party ID.
COMPANY_NAMES = {"Pd1467948e616a26f": "Bennett Motor Group Ltd"}


def score(seed, key, purpose):
    return int(digest([seed, key, purpose])[:12], 16)


def originate(start, count, seed, domain, *, release=BANK):
    from scripts.credit_data import contracts

    rows = contracts(
        start,
        count,
        seed,
        domain,
        bank=True,
        company_names=COMPANY_NAMES if release == BANK else None,
    )
    underwrite(rows, seed)
    return rows


def underwrite(rows, seed):
    """Issue dated approvals from origination terms before any valuation or use."""
    # Independent RNG streams keep names, facilities and ledger history stable.
    ratings = []
    for review, subject, _, *facts in rows["ratings"]:
        percentile = score(seed, subject, "rating") % 100
        move = score(seed, review, "migration") % 11 - 5
        grade = next(
            label
            for threshold, label in [
                (2, "CCC"),
                (9, "B"),
                (33, "BB"),
                (61, "BBB"),
                (84, "BBB+"),
                (106, "A"),
            ]
            if percentile + move < threshold
        )
        ratings.append((review, subject, grade, *facts))
    rows["ratings"] = ratings
    parties = {p[4]: p[0] for p in rows["parties"]}
    borrowers = {b[0]: parties[b[3]] for b in rows["borrowers"]}
    trading = {c[0]: parties[c[3]] for c in rows["counterparties"]}
    risk = {r[0]: parties[r[3]] for r in rows["subjects"]}
    primary = {party: subject for subject, party in reversed(list(risk.items()))}
    # A trading allowance is set at approval, independent of future market moves.
    # The offsetting contract shares the existing allowance.
    proposals = defaultdict(list)
    for _, b, _, _, ccy, limit, end, _, begin, *_ in rows["lines"]:
        proposals[borrowers[b]].append((begin, end, amount(limit, RATES[ccy])))
    for _, b, ccy, face, _, end, recorded in rows["sureties"]:
        proposals[borrowers[b]].append((recorded[:10], end, amount(face, RATES[ccy])))
    for contract, c, _, _, ccy, recorded in rows["trades"]:
        if not contract.startswith("H"):
            proposals[trading[c]].append(
                (recorded[:10], OPEN, amount(100_000_000, RATES[ccy]))
            )

    def control(day):
        children = defaultdict(set)
        for _, parent, child, right, _, begin, end, recorded, disputed in rows["edges"]:
            if (
                right == "control"
                and not disputed
                and begin <= day <= end
                and recorded[:10] <= day
            ):
                children[parent].add(child)
        return children

    # Minority holdings and divestitures can create new standalone groups.
    # Acquisitions do not automatically increase the buyer's approved limit.
    approvals = list(rows["limits"])
    covered = {risk[r[1]] for r in approvals if r[2] == "group"}
    dates = {p[10] for p in rows["parties"]}
    for edge in rows["edges"]:
        dates.add(max(edge[5], edge[7][:10]))
        if edge[6] != OPEN:
            dates.add(dateplus(edge[6], 1))
    for day in sorted(dates):
        owned = set().union(*control(day).values())
        for p in rows["parties"]:
            key = p[0]
            if key in covered or key in owned or p[10] > day:
                continue
            approvals.append(
                (
                    "Standalone" + key,
                    primary[key],
                    "group",
                    "gross",
                    0,
                    "USD",
                    "approved",
                    "CreditCommittee",
                    day,
                    OPEN,
                    stamp(day),
                    "",
                )
            )
            covered.add(key)
    issued = []
    for (
        policy,
        subject,
        scope,
        basis,
        _,
        ccy,
        decision,
        authority,
        begin,
        end,
        recorded,
        prior,
    ) in approvals:
        parent = risk[subject]
        members = {parent}
        if scope == "group":
            children = control(begin)
            frontier = [parent]
            while frontier:
                additions = children[frontier.pop()] - members
                members.update(additions)
                frontier.extend(additions)
        budget = sum(
            v for k in members for lo, hi, v in proposals[k] if lo <= begin <= hi
        )
        margin = 5 + score(seed, policy, "buffer") % 46
        step = 1_000_000 if budget < 50_000_000 else 5_000_000
        cap = max(
            step, ((budget * (100 + margin) + 100 * step - 1) // (100 * step)) * step
        )
        issued.append(
            (
                policy,
                subject,
                scope,
                basis,
                cap,
                ccy,
                decision,
                authority,
                begin,
                end,
                recorded,
                prior,
            )
        )
    rows["limits"] = issued


def acquisitions(rows, roots, seed):
    """Model occasional acquisitions of smaller firms using original credit volumes."""
    owners = {r[4]: r[0] for r in rows["parties"]}
    borrowers = {r[0]: owners[r[3]] for r in rows["borrowers"]}
    parents = {r[2]: r[1] for r in rows["edges"] if r[3] == "control" and r[5] == START}
    volume = defaultdict(int)
    for _, b, _, _, ccy, value, _, _, begin, *_ in rows["lines"]:
        if begin != START:
            continue
        root = borrowers[b]
        while root in parents:
            root = parents[root]
        volume[root] += amount(value, RATES[ccy])
    candidates = sorted(roots, key=lambda k: score(seed, k, "acquisition"))
    used = set()
    for buyer in candidates:
        if buyer in used:
            continue
        target = next(
            (
                k
                for k in candidates
                if k not in used
                and 15 * volume[buyer] <= 100 * volume[k] <= 50 * volume[buyer]
                and volume[k]
            ),
            None,
        )
        if target:
            yield buyer, target
            used.update((buyer, target))
        if len(used) >= 2 * ((len(roots) + 24) // 50):
            break


def rates(seed):
    """Bounded monthly treasury paths, including a narrow HKD band. All prices are synthetic."""
    for c, base in RATES.items():
        rate = base
        for day in CLOSES:
            if c != "USD":
                width = 5 if c == "HKD" else 250
                shift = score(seed, c + day, "monthly FX") % (2 * width + 1) - width
                rate = (rate * (10000 + shift) + 5000) // 10000
                if c == "HKD":
                    rate = max(1274, min(1290, rate))
            yield c, "USD", day, "close", rate, "Treasury", stamp(day)
