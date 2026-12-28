"""Synthetic source records for the isolated 2.1 bank. No answer data."""

from collections import defaultdict

from harbor.contract import MONTHS, OPEN, RATES, START, digest, stamp
from harbor.credit_catalog import FIELDS, TIME
from scripts.generate_sources import build


def contracts(start, count, seed, domain, *, bank=False, company_names=None):
    """Issue offsetting contracts in the trading register before the observation pass."""
    rows = build(
        start, count, seed, domain, verified_directory=bank, company_names=company_names
    )
    # Record changes of control independently of the bank's approval lists.
    # Targets have no previous parent or other incoming relationship.
    subject_ids = {r[1] for r in rows["limits"] if r[2] == "group"}
    regs_with_limits = {r[3] for r in rows["subjects"] if r[0] in subject_ids}
    incoming = {r[2] for r in rows["edges"]}
    roots = sorted(
        {
            r[0]
            for r in rows["parties"]
            if r[4] in regs_with_limits and r[0] not in incoming and r[10] == START
        }
    )
    date = "2025-12-15"
    deals = zip(roots[::7], roots[1::7])
    if bank:
        from scripts.credit_bank import acquisitions

        deals = acquisitions(rows, roots, seed)
    for buyer, target in deals:
        event = "Acq" + target
        rows["edges"].append(
            (event, buyer, target, "control", 8000, date, OPEN, stamp(date), 0)
        )
        rows["declarations"].append(
            ("New" + target, target, "complete", event, date, OPEN, stamp(date))
        )
    regs = {r[0]: r for r in rows["trade_register"]}
    for i, (trade, cp, _, book, ccy, when) in enumerate(rows["trades"][:]):
        if i % 3 == 0:
            continue
        offset = "H" + trade
        rows["trade_register"].append((offset, *regs[trade][1:]))
        rows["trades"].append((offset, cp, "forward", book, ccy, when))
        for d in MONTHS:
            if d >= when[:10]:
                rows["marks"].append((offset, d, ccy, 0, stamp(d)))
    return rows


def extend(rows, offset, seed, *, bank=False):
    out = defaultdict(list)

    def emit(table, *values, first=START, last=OPEN, recorded=None):
        assert len(values) == len(FIELDS[table]) - len(TIME), table
        out[table].append((*values, first, last, recorded or stamp(first)))

    ps = [p for p in rows["parties"] if p[10] == START]
    by_reg = {p[4]: p[0] for p in ps}
    local = {a[0]: a[3] for a in rows["borrowers"] if a[3] in by_reg}
    subjects = {r[3]: r[0] for r in reversed(rows["subjects"]) if r[3] in by_reg}
    risk = {by_reg[reg]: sub for reg, sub in subjects.items()}
    previous = build(offset - 125, 1, seed, "corporate")["parties"] if offset else ps
    remote = [p[4] for p in previous if p[10] == START]
    accounts = defaultdict(list)
    for acc in rows["accounts"]:
        if acc[5] == "servicing":
            accounts[acc[2]].append(acc[0])
    securities = defaultdict(list)
    for s in rows["security"]:
        securities[s[1]].append(s[2])
    for pledge, _, ccy, born, value, _ in rows["pledges"]:
        for j, day in enumerate(MONTHS):
            if day >= born:
                emit(
                    "appraisals",
                    pledge + day,
                    "A" + pledge,
                    pledge,
                    ccy,
                    day,
                    value * (97 + j % 6) // 100,
                    first=day,
                    last=day,
                )
    ranks = defaultdict(int)
    loans = defaultdict(list)
    lending = list(local)
    budgets = defaultdict(int)
    proposals = defaultdict(dict)
    for i, line in enumerate(rows["lines"]):
        f, b, bridge, _, ccy, limit, _, _, start, until, _ = line
        pool = "P" + f
        joint = None
        if i % 9 == 1 and b in local:
            joint = next(
                (
                    k
                    for k in lending[i % len(lending) :] + lending
                    if local[k] != local[b]
                ),
                None,
            )
        if joint:
            rows["co_borrowers"].append(
                ("J" + f, f, joint, "co-borrower", start, until, stamp(start))
            )
        obs = ["O" + f] + (["J" + f] if i % 7 == 0 else [])
        for j, o in enumerate(obs):
            basis = "joint and several" if joint else "sole"
            emit("obligations", o, f, b, "Harbor", basis, pool, first=start, last=until)
            for liable in [b] + ([joint] if joint else []):
                emit(
                    "liabilities", o + liable, o, liable, basis, first=start, last=until
                )
            for a in accounts[bridge]:
                emit(
                    "servicing",
                    a + o,
                    a,
                    o,
                    10000 if len(obs) == 1 else (6000, 4000)[j],
                    first=start,
                    last=until,
                )
            loans[ccy].append((o, b, limit // len(obs), start, until))
            for pledge in securities[f]:
                ranks[pledge] += 1
                interest = o + pledge
                emit(
                    "interests",
                    interest,
                    o,
                    "A" + pledge,
                    pledge,
                    b,
                    ranks[pledge],
                    ccy,
                    limit,
                    first=start,
                    last=until,
                )
                emit(
                    "opinions",
                    "OP" + interest,
                    interest,
                    "security",
                    "home",
                    1,
                    2000,
                    "2026-12-31",
                    first=start,
                )
        if b in local and start == START:
            budgets[by_reg[local[b]]] += limit * RATES[ccy] // 10000
        if bank and start == START:
            # Original Harbor participation, once per facility for each liable customer.
            share = 6000 if i % 5 == 0 else 10000
            for borrower in [b] + ([joint] if joint else []):
                proposals[by_reg[local[borrower]]][f] = (
                    limit * share * RATES[ccy] // 100_000_000
                )
        for component in ["commitment", "funded", "standby"]:
            share = (
                {"commitment": 6000, "funded": 6500, "standby": 5000}[component]
                if i % 5 == 0
                else 10000
            )
            firsts = [(start, share)]
            if share < 10000 and start < "2025-07-01" <= until:
                firsts.append(("2025-07-01", share - 2000))
            for effective, portion in firsts:
                for lender, weight in [
                    ("Harbor", portion),
                    ("PartnerBank", 10000 - portion),
                ]:
                    if weight:
                        emit(
                            "participations",
                            f + component + lender,
                            f,
                            lender,
                            component,
                            weight,
                            weight,
                            0,
                            first=effective,
                            last=until,
                        )
        if i % 3 != 2:
            emit(
                "uses",
                "U" + f,
                pool,
                "I" + f,
                "reserved" if i % 3 == 0 else "independent",
                ccy,
                limit // 10,
                first=start,
                last=until,
            )

    for ccy, book in loans.items():
        pairs = [book[i : i + 2] for i in range(0, len(book), 2)]
        # Reciprocal cross-guarantees are contractual roles, never inferred by the analyst.
        for i, pair in enumerate(pairs):
            g = "R" + pair[0][0]
            cap = "C" + g
            own = {local.get(b) for _, b, *_ in pair}
            candidate = (
                local.get(pairs[i ^ 1][0][1])
                if (i ^ 1) < len(pairs) and i % 12 in (2, 3)
                else None
            )
            pool = remote if offset and i % 5 == 0 else [p[4] for p in ps]
            provider = (
                candidate
                if candidate and candidate not in own
                else next(
                    p
                    for p in pool[i % len(pool) :] + pool + [p[4] for p in ps]
                    if p not in own
                )
            )
            emit("roles_on_contract", g + "P", g, provider, "provider")
            emit("roles_on_contract", g + "B", g, "Harbor", "beneficiary")
            if i == 0:
                replacement = next(p[4] for p in ps if p[4] not in own | {provider})
                emit(
                    "roles_on_contract",
                    g + "P",
                    g,
                    replacement,
                    "provider",
                    first="2025-12-30",
                    recorded=stamp("2026-01-02"),
                )
            ceiling = max(1, sum(t[2] for t in pair) // 4)
            emit("guarantee_register2", "I" + g, g, "default")
            emit("caps", cap, ccy, ceiling, "received", "default")
            if i % 3 == 0:
                emit(
                    "cap_events",
                    "E" + g,
                    cap,
                    "payment",
                    ceiling // 10,
                    first="2025-09-01",
                )
            emit(
                "opinions",
                "OP" + g,
                g,
                "principal",
                "home",
                int(i % 17 != 6),
                0,
                "2026-12-31",
            )
            for j, (o, b, _, start, until) in enumerate(pair):
                emit(
                    "coverages",
                    g + o,
                    g,
                    o,
                    cap,
                    "principal",
                    10000,
                    j + 1,
                    first=start,
                    last=until,
                )
    # Set credit budgets from origination bands, before subsequent transactions
    # and changes of control. Do not derive limits from the reporting result.
    children = defaultdict(set)
    for _, a, b, right, _, start, end, _, disputed in rows["edges"]:
        if right == "control" and not disputed and start <= "2024-12-31" <= end:
            children[a].add(b)

    def approve(k, mode, members, parent=""):
        s = risk[k]
        scope = "S" + s + mode
        review_due = "2026-01-31"
        if bank and int(digest([seed, scope, "renewal"])[:8], 16) % 127 == 0:
            review_due = "2025-11-30"
        for m in sorted(members):
            emit(
                "perimeters",
                scope + risk[m],
                scope,
                s,
                risk[m],
                mode,
                "CreditRisk",
                "approved",
                review_due,
            )
        budget = sum(budgets[m] for m in members)
        step = 50000000
        factor = 90 + int(digest([seed, k, mode])[:4], 16) % 66
        if bank:
            # Joint contracts count once, even inside overlapping approved scopes.
            budget = sum(
                {f: v for m in members for f, v in proposals[m].items()}.values()
            )
            factor = 105 + int(digest([seed, k, mode])[:4], 16) % 46
        cap = max(1, (budget * factor // 100 + step - 1) // step) * step
        emit(
            "credit_limits",
            "L" + scope,
            scope,
            parent,
            "commitment",
            "USD",
            cap,
            "",
            "CreditRisk",
        )
        return "L" + scope

    group_subjects = {
        r[1] for r in rows["limits"] if r[2] == "group" and (not bank or r[8] == START)
    }
    for s in sorted(group_subjects):
        k = next((k for k, v in risk.items() if v == s), None)
        if not k:
            continue
        members = {k}
        while True:
            more = set().union(*(children[a] for a in members)) - members
            if not more:
                break
            members.update(more)
        parent = approve(k, "control", members & risk.keys())
        if len(members) > 1:
            approve(k, "list", members & risk.keys())
            sub = next(iter(sorted((members - {k}) & risk.keys())), None)
            if sub:
                approve(sub, "list", [sub], parent)
    for i in range(1, len(ps), 6):
        a, b = ps[i][0], ps[(i + 13) % len(ps)][0]
        emit("dependencies", "D" + a, a, b, "sales", 55 + i % 35, 100, i % 2)
        if a in risk and b in risk and i % 4 == 1:
            approve(a, "connected", {a, b})
    portfolios = defaultdict(list)
    for trade, cp, _, book, ccy, when in rows["trades"]:
        net = "N" + trade.removeprefix("H")
        term = (trade, trade, "M" + cp, net, "V" + cp, "Harbor", "home", 10000000, ccy)
        portfolios[net].append((term, when[:10]))
        emit("trade_terms", *term, first=when[:10])
    positive = {(t, d): v for t, d, _, v, _ in rows["marks"]}
    posted = set()
    for i, (net, context) in enumerate(portfolios.items()):
        terms = sorted(t for t, _ in context)
        start = context[0][1]
        ccy = terms[0][-1]
        assigned = next(
            (
                "A" + p[0]
                for p in rows["pledges"]
                if p[2] == ccy and p[3] == START and p[0] not in posted
            ),
            None,
        )
        asset = assigned if i % 23 == 0 and assigned else "V" + net
        if asset.startswith("A"):
            posted.add(asset[1:])
        margin = ("E" + net, net, asset, ccy, 500, 200, 0)
        emit("margin_state", *margin, first=start)
        emit(
            "opinions",
            "OP" + net,
            net,
            "netting",
            "home",
            int(i % 19 != 3),
            0,
            "2026-12-31",
            first=start,
        )
        for day in MONTHS:
            if day < start:
                continue
            values = []
            for term in terms:
                trade = term[1]
                signed = positive[trade, day]
                if trade.startswith("H"):
                    pct = 30 + int(digest([trade, day, seed])[:4], 16) % 90
                    signed = -(positive[trade[1:], day] * pct // 100)
                value = (trade + day, trade, day, ccy, signed)
                values.append(value)
                emit("fair_values", *value, first=day, last=day)
            if i % 13 != 0:
                import os

                if os.getenv("HARBOR_OPERATIONAL") == "1":
                    from harbor.contract import canonical

                    ref = canonical(
                        [
                            [[t[0], stamp(d)] for t, d in sorted(context)],
                            [margin[0], stamp(start)],
                            [[v[0], stamp(day)] for v in values],
                        ]
                    )
                else:
                    ref = digest([terms, margin, values])
                emit(
                    "risk_runs",
                    "R" + net + day,
                    net,
                    "Harbor",
                    ref,
                    "Synthetic-PFE-2",
                    365,
                    9500,
                    "base",
                    ccy,
                    125000 + i,
                    "approved",
                    "",
                    first=day,
                    last=day,
                )
    rows.update({k: out[k] for k in FIELDS})
    return rows
