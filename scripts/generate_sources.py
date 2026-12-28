"""Synthetic source events. Runs only on the source-owner side, never in the service."""

from collections import defaultdict
from random import Random

from harbor.contract import (
    COUNTRIES,
    DIRS,
    FIELDS,
    GRADES,
    MONTHS,
    OPEN,
    RATES,
    START,
    dateplus,
    require,
    stamp,
)

COUNTRY = " ".join(COUNTRIES.values()).split()
INDUSTRY = [
    "10",
    "13",
    "21",
    "26",
    "28",
    "33",
    "35",
    "41",
    "46",
    "49",
    "62",
    "64",
    "86",
]
DAYS = [dateplus(START, i) for i in range(1127)]
CLOSES = sorted(MONTHS + ["2025-11-28"])
WORDS = [
    "Oak",
    "Fern",
    "Larch",
    "Cove",
    "Hill",
    "Bank",
    "Bay",
    "Birch",
    "Maple",
    "Stone",
    "Coast",
    "Lake",
    "Wind",
    "Prairie",
    "Bright",
    "Ash",
    "River",
    "Sun",
    "Coral",
    "Delta",
]
NOUNS = [
    "Industries",
    "Works",
    "Foods",
    "Textiles",
    "Distribution",
    "Networks",
    "Labs",
    "Trading",
    "Motors",
    "Holdings",
    "Technology",
    "Systems",
    "Materials",
    "Logistics",
    "Energy",
]


def reference_rows():
    return [
        (
            c,
            "USD",
            d,
            "close",
            r if c == "USD" else r + (i % 8 - 3) * 89,
            "Treasury",
            stamp(d),
        )
        for c, r in RATES.items()
        for i, d in enumerate(CLOSES)
    ]


def build(start, count, seed, domain, *, verified_directory=False, company_names=None):
    out = defaultdict(list)

    def put(t, *r):
        require(len(r) == len(FIELDS[t]), t + " field mismatch")
        out[t].append(r)

    for g in range(start, start + count):
        group(
            g,
            Random(f"{seed}/{g}"),
            domain,
            put,
            verified_directory=verified_directory,
            company_names=company_names,
        )
    return out


def group(g, rng, domain, put, *, verified_directory=False, company_names=None):
    retail = domain == "retail"
    case = domain == "cases"

    def key(tag):
        return tag + f"{rng.getrandbits(64):016x}"

    def pick(values):
        return rng.choice(values)

    def draw(a, b):
        return rng.randint(a, b)

    def chance(p):
        return rng.random() < p

    def register(
        t, i, owner, c, bridge="", end=OPEN, begin=START, early="", state="issued"
    ):
        put(
            t + "_register", i, owner, c, begin, end, early, state, bridge, stamp(begin)
        )

    def filing(
        k,
        role,
        code,
        begin,
        finish=OPEN,
        recorded=None,
        designation="primary",
        approved=1,
        replaces="",
    ):
        ev = key("J")
        put(
            "filings",
            ev,
            k,
            role,
            code,
            designation,
            begin,
            finish,
            stamp(recorded or begin),
            approved,
            replaces,
        )
        return ev

    def edge(
        a, b, kind="control", from_day=START, to_day=OPEN, recorded=None, disputed=0
    ):
        ev = key("E")
        put(
            "edges",
            ev,
            a,
            b,
            kind,
            draw(5300, 10000) if kind == "control" else draw(50, 3000),
            from_day,
            to_day,
            stamp(recorded or from_day),
            disputed,
        )
        incoming[b].append((ev, recorded or from_day))

    n = 3 if retail else (6 if case else (9 if g % 61 == 0 else draw(1, 8)))
    ids = [key("P") for _ in range(n)]
    incoming = defaultdict(list)
    if not retail:
        for j in range(1, n):
            if case and g % 16 == 7 and j == 1:
                continue
            if j == n - 1 and g % 71 == 6:
                edge(ids[0], ids[j], from_day="2026-01-01")
            elif j == 1 and g % 29 == 5:
                edge(ids[0], ids[j], "minority")
            elif j == 1 and g % 37 == 3:
                edge(ids[0], ids[j], to_day="2025-06-30")
            elif j == 3 and g % 13 == 2:
                edge(ids[0], ids[j], to_day="2025-10-31")
                edge(ids[1], ids[j], from_day="2025-11-01", recorded="2025-12-07")
            else:
                edge(ids[j - 1 if g % 61 == 0 else draw(0, j - 1)], ids[j])
        if (
            n >= 5
            and g % 41 == 0
            and g % 61 != 0
            and g % 29 != 5
            and g % 37 != 3
            and g % 13 != 2
        ):
            edge(ids[1], ids[3])
        if case and g % 16 == 7:
            edge(ids[1], ids[2])
        if case and g % 16 == 1:
            edge(ids[2], ids[0])
        if case and g % 16 == 2:
            edge(ids[4], ids[1], disputed=1)
    people = []
    for j, k in enumerate(ids):
        onboard = j == n - 1 and j != 0 and g % 71 == 6 and not retail
        born = "2026-01-01" if onboard else START
        country = COUNTRY[g % len(COUNTRY)] if j == 0 else pick(COUNTRY)
        sector = (
            INDUSTRY[(g // len(COUNTRY)) % len(INDUSTRY)] if j == 0 else pick(INDUSTRY)
        )
        stem = pick(WORDS) + pick(WORDS) + " " + pick(NOUNS)
        name = (
            "Client " + key("Z")[:7]
            if retail
            else stem + " " + key("")[:6].upper() + " Ltd"
        )
        # Always consume the original random draws so identifiers and balances
        # stay reproducible. All five source directories use this same name.
        if domain == "corporate" and company_names and k in company_names:
            name = company_names[k]
            stem = name.removesuffix(" Ltd")
        reg = key("R")
        tax = key("T")
        city = pick(WORDS) + "ton"
        postal = str(draw(10000, 99999))
        formed = f"{draw(1950, 2007)}-{draw(1, 12):02d}-{draw(1, 28):02d}"
        put(
            "parties",
            k,
            name,
            stem + "|" + name.split()[0],
            country,
            reg,
            tax,
            postal,
            city,
            formed,
            "person" if retail else "company",
            born,
            OPEN,
            stamp(born),
        )
        for recorded in sorted({born} | {d for ev, d in incoming[k] if d >= born}):
            disclosed = [ev for ev, d in incoming[k] if d <= recorded]
            put(
                "declarations",
                key("D"),
                k,
                (
                    "incomplete"
                    if case and g % 16 == 3 and j == 2
                    else "complete" if disclosed else "none"
                ),
                ",".join(disclosed),
                born,
                OPEN,
                stamp(recorded),
            )
        filing(k, "registration", country, born)
        filing(k, "headquarters", pick(COUNTRY), born)
        filing(k, "site", country, born)
        if chance(0.25):
            filing(k, "site", pick(COUNTRY), born, designation="secondary")
        filing(k, "risk_country", pick(COUNTRY), born)
        if not retail:
            if j and born == START and chance(0.07):
                filing(k, "activity", pick(INDUSTRY), born, "2025-06-30")
                filing(k, "activity", sector, "2025-07-01", recorded="2025-08-02")
            elif not (case and g % 16 == 4 and j == 2):
                filing(k, "activity", sector, born)
            if chance(0.3):
                filing(k, "activity", pick(INDUSTRY), born, designation="secondary")
            if case and g % 16 == 5 and j == 2:
                filing(k, "activity", "99", born)
        people.append((k, name, country, reg, tax, postal, formed, city, born))
    locals_ = []
    for j, (k, name, cc, reg, tax, post, formed, city, born) in enumerate(people):
        row = {}
        for s, t in DIRS.items():
            if retail and s == "trading":
                continue
            # Source-signed registration evidence is supplied only for constrained exceptions.
            many = 2 if chance(0.06) else 1
            row[s] = []
            for v in range(many):
                local = key(s[0].upper())
                row[s].append(local)
                uncertain = (
                    j > 0
                    and not retail
                    and (chance(0.027) or case and j == 2 and g % 8 in (0, 6))
                )
                if uncertain and verified_directory and domain == "corporate":
                    # Preserve all other seeded events, including the ID sequence.
                    # Emit the original customer's own registration at onboarding.
                    key("A")
                    chance(0.4)
                    uncertain = False
                if uncertain:
                    offered = [reg, people[(j - 1) % n][3]]
                    none = case and g % 8 == 6
                    put(
                        t,
                        local,
                        "Unknown " + key("A"),
                        cc,
                        "",
                        "",
                        "",
                        "",
                        "",
                        born,
                        born,
                        OPEN,
                        stamp(born),
                        "" if none else ",".join(offered),
                        "" if none else "Registry",
                        int(none or chance(0.4)),
                    )
                else:
                    put(
                        t,
                        local,
                        name if v == 0 else name.upper(),
                        cc,
                        reg,
                        tax,
                        post,
                        formed,
                        city,
                        born,
                        born,
                        OPEN,
                        stamp(born),
                        "",
                        "",
                        0,
                    )
        locals_.append(row)

    def ledger(
        cif,
        bridge,
        c,
        maxdraw,
        product="servicing",
        holder2=None,
        begin=START,
        closed=OPEN,
    ):
        acc = key("A")
        branch = "Branch" + str(draw(1, 11))
        initial = branch
        register("account", acc, cif, c, bridge, closed, begin)
        opening = draw(0, maxdraw // 3) if begin == START else 0
        put(
            "accounts",
            acc,
            cif,
            bridge,
            c,
            branch,
            product,
            begin,
            closed,
            opening,
            stamp(begin),
        )
        put(
            "holders",
            key("H"),
            acc,
            cif,
            "owner",
            5000 if holder2 else 10000,
            begin,
            closed,
            stamp(begin),
        )
        if holder2:
            put(
                "holders",
                key("H"),
                acc,
                holder2,
                "owner",
                5000,
                begin,
                closed,
                stamp(begin),
            )
        if chance(0.09) and begin == START and closed > "2025-06-30":
            put("branches", key("B"), acc, branch, begin, "2025-06-30", stamp(begin))
            put(
                "branches",
                key("B"),
                acc,
                "Branch12",
                "2025-07-01",
                closed,
                stamp("2025-07-01"),
            )
            branch = "Branch12"
        else:
            put("branches", key("B"), acc, branch, begin, closed, stamp(begin))
        start = DAYS.index(begin) if begin != START else 0
        stop = 1126 if closed >= DAYS[-1] else DAYS.index(closed)
        length = draw(22, 65) if begin == START else 6
        times = (
            sorted(draw(start, stop) for _ in range(length))
            if not chance(0.035)
            else []
        )
        if times and chance(0.38):
            times[-1] = times[-2]
        if closed <= DAYS[-1]:
            times = [d for d in times if d < stop] + [stop]
        value = opening
        pos = 0
        prev = 0
        credit = debit = 0
        for end in sorted(set(MONTHS) | ({closed} if closed <= MONTHS[-1] else set())):
            if end < begin or end > closed:
                continue
            while pos < len(times) and DAYS[times[pos]] <= end:
                day = DAYS[times[pos]]
                reverse = 0
                if day == closed:
                    delta = -value
                elif pos and times[pos] == times[pos - 1] and chance(0.68):
                    delta = -prev
                    reverse = pos

                else:
                    delta = draw(0, maxdraw - value) if chance(0.5) else -draw(0, value)
                value += delta
                pos += 1
                kind = (
                    "reversal"
                    if reverse
                    else (
                        ("draw" if delta >= 0 else "repayment")
                        if product == "servicing"
                        else ("deposit" if delta >= 0 else "withdrawal")
                    )
                )
                purpose = (
                    pick(["invoice", "scheduled", "transfer"]) if chance(0.18) else ""
                )
                booked = day + f"T{pos // 60:02d}:{pos % 60:02d}:00Z"
                put(
                    "postings",
                    acc,
                    pos,
                    booked,
                    dateplus(day, 1) if chance(0.08) else day,
                    delta,
                    c,
                    kind,
                    reverse,
                    purpose,
                    (
                        "core/" + pick(locals_)["core"][0]
                        if purpose and chance(0.5)
                        else ""
                    ),
                    booked,
                )
                prev = delta
                credit += max(delta, 0)
                debit += max(-delta, 0)
            put(
                "statements",
                acc,
                end,
                value,
                pos,
                credit,
                debit,
                1 if pos else 0,
                pos,
                stamp(end),
            )
        return initial, branch

    collateral = []
    shared = key("S")
    for j, (k, name, cc, reg, tax, post, formed, city, born) in enumerate(people):
        loc = locals_[j]
        sub = loc["risk"][0]
        fresh = (
            GRADES[(g // (len(COUNTRY) * len(INDUSTRY))) % len(GRADES)]
            if j == 0
            else pick(GRADES)
        )
        scale = "personal-1" if retail else "HC-6-v1"
        if retail:
            fresh = pick(["R1", "R2", "R3"])
        if born == START:
            put(
                "ratings",
                key("V"),
                sub,
                pick(GRADES) if not retail else "R2",
                scale,
                "2024-11-11",
                stamp("2024-11-11"),
                "active",
                "",
                "stable",
            )
        if j == 0 or chance(0.8):
            effective = max(
                born, dateplus("2025-12-31", -draw(1, 350 if j == 0 else 520))
            )
            put(
                "ratings",
                key("V"),
                sub,
                fresh,
                scale,
                effective,
                stamp(effective),
                "withdrawn" if j and chance(0.04) else "active",
                "",
                pick(["negative", "positive", "stable"]),
            )
        if j == 0 or chance(0.2):
            limit = key("L")
            scope = "personal" if retail else "group" if j == 0 else "entity"
            put(
                "limits",
                limit,
                sub,
                scope,
                "gross",
                draw(1, 90) * 1000000,
                "USD",
                "approved",
                "CreditCommittee",
                born,
                OPEN,
                stamp(born),
                "",
            )
            if g % 4 == 0 and born == START:
                put(
                    "limits",
                    key("L"),
                    sub,
                    scope,
                    "gross",
                    draw(1, 90) * 1000000,
                    "USD",
                    "approved",
                    "CreditCommittee",
                    "2025-07-01",
                    OPEN,
                    stamp("2025-07-01"),
                    limit,
                )
        if retail:
            if j == 1:
                put(
                    "roles",
                    key("X"),
                    k,
                    "external:" + key("O"),
                    "signatory",
                    born,
                    OPEN,
                    stamp(born),
                )
            if j == 0:
                ledger(
                    loc["core"][0], "", "USD", 500000, "deposit", locals_[1]["core"][0]
                )
            if j == 1 or (j == 2 and g % 2):
                continue
            if j == 2:
                ledger(loc["core"][0], "", "USD", 800000, "deposit")
            if g % 3 == 1:
                continue
        if j and born == START and chance(0.12):
            continue
        currency = pick(list(RATES))
        for f in range(1 + int(chance(0.43))):
            borrower = pick(loc["lending"])
            c = currency if not f or chance(0.76) else pick(list(RATES))
            facility = key("F")
            bridge = key("B")
            maturity = dateplus(
                "2025-12-31", pick([draw(1, 91), draw(91, 2300), draw(365, 1800)])
            )
            if j and chance(0.045):
                maturity = pick(
                    ["2025-06-30", "2025-12-31", "2026-03-31", "2026-04-01"]
                )
            maturity = max(maturity, born)
            cap = draw(1000000, 9000000000)
            register("facility", facility, borrower, c, bridge, maturity, born)
            put(
                "lines",
                facility,
                borrower,
                bridge,
                (
                    "personal"
                    if retail
                    else pick(["revolver", "working_capital", "trade_finance"])
                ),
                c,
                cap,
                maturity,
                draw(60, 500),
                born,
                maturity,
                stamp(born),
            )
            pledge = shared if chance(0.57) else key("S")
            if pledge not in collateral:
                collateral.append(pledge)
                put(
                    "pledges",
                    pledge,
                    pick(["inventory", "property", "deposit"]),
                    c,
                    born,
                    draw(500000, 12000000000),
                    stamp(born),
                )
            put("security", key("E"), facility, pledge, born, maturity, stamp(born))
            if retail and j == 0 and g % 2 == 0:
                put(
                    "co_borrowers",
                    key("H"),
                    facility,
                    locals_[1]["lending"][0],
                    "co-borrower",
                    born,
                    maturity,
                    stamp(born),
                )
            legs = pick([1, 1, 1, 2, 3])
            branches = []
            for leg in range(legs):
                branches.append(
                    ledger(
                        pick(loc["core"]),
                        bridge,
                        c,
                        cap // legs,
                        begin=born,
                        closed=maturity,
                    )
                )
            if chance(0.6):
                periods = [(born, maturity, 0)]
                if any(a != b for a, b in branches):
                    periods = [(born, "2025-06-30", 0), ("2025-07-01", maturity, 1)]
                for lo, hi, version in periods:
                    assigned = sorted({row[version] for row in branches})
                    for b, w in zip(
                        assigned,
                        {1: [10000], 2: [7000, 3000], 3: [4000, 3500, 2500]}[
                            len(assigned)
                        ],
                    ):
                        put(
                            "weights",
                            key("W"),
                            facility,
                            b,
                            w,
                            "AllocationBoard",
                            lo,
                            hi,
                            stamp(lo),
                        )
        if retail:
            continue
        if chance(0.45):
            gu = key("G")
            end = dateplus("2025-12-31", draw(-100 if born == START else 5, 1350))
            register("guarantee", gu, loc["lending"][0], currency, end=end, begin=born)
            put(
                "sureties",
                gu,
                loc["lending"][0],
                currency,
                draw(50000, 500000000),
                "performance",
                end,
                stamp(born),
            )
        if chance(0.61):
            trade = key("T")
            register("trade", trade, loc["trading"][0], currency, begin=born)
            put(
                "trades",
                trade,
                loc["trading"][0],
                pick(["swap", "forward", "option"]),
                "Market",
                currency,
                stamp(born),
            )
            for day in CLOSES:
                if day >= born:
                    put("marks", trade, day, currency, draw(0, 200000000), stamp(day))
