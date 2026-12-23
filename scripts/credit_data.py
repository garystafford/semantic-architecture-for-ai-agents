"""Additional synthetic contract events issued only for the separate credit release."""

from collections import defaultdict

from hc16.contract import MONTHS, OPEN, START, digest, stamp
from hc16.credit_catalog import FIELDS, TIME
from scripts.h16_generate import build


def extend(rows, offset, seed):
    out = defaultdict(list)

    def emit(table, *values, first=START, last=OPEN, recorded=None):
        assert len(values) == len(FIELDS[table]) - len(TIME), table
        out[table].append((*values, first, last, recorded or stamp(first)))

    # The registry reference comes from an independent counterparty filing.
    # Use a different storage batch for some providers. No match decisions in data.
    previous = build(max(0, offset - 125), 1, seed, "corporate") if offset else rows
    providers = [p[4] for p in previous["parties"]]
    accounts = defaultdict(list)
    for acc in rows["accounts"]:
        if acc[5] == "servicing":
            accounts[acc[2]].append(acc[0])
    securities = defaultdict(list)
    for s in rows["security"]:
        securities[s[1]].append(s[2])
    by_currency = defaultdict(list)
    for i, line in enumerate(rows["lines"]):
        f, borrower, bridge, _, ccy, limit, _end, _, start, until, when = line
        pool = "P" + f
        obs = ["O" + f] + (["J" + f] if i % 7 == 0 else [])
        for j, o in enumerate(obs):
            emit(
                "obligations",
                o,
                f,
                borrower,
                "Harbor",
                "sole",
                pool,
                first=start,
                last=until,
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
            by_currency[ccy].append((o, borrower, limit, until))
            for k, asset in enumerate(securities[f]):
                emit(
                    "interests",
                    o + asset,
                    o,
                    "A" + asset,
                    asset,
                    borrower,
                    k + 1,
                    ccy,
                    limit,
                    first=start,
                    last=until,
                )
        for component in ["commitment", "funded", "standby"]:
            share = 6000 if i % 5 == 0 else 10000
            emit(
                "participations",
                f + component,
                f,
                "Harbor",
                component,
                share,
                share,
                0,
                first=start,
                last=until,
            )
        # Standbys are distinct from the historic surety book.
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
    for ccy, loans in by_currency.items():
        for i in range(0, len(loans), 2):
            pair = loans[i : i + 2]
            g = "R" + pair[0][0]
            cap = "C" + g
            provider = providers[(i // 2) % len(providers)]
            emit("roles_on_contract", g + "P", g, provider, "provider")
            emit("roles_on_contract", g + "B", g, "Harbor", "beneficiary")
            if i == 0 and len(providers) > 1:
                emit(
                    "roles_on_contract",
                    g + "P",
                    g,
                    providers[1],
                    "provider",
                    first="2025-12-30",
                    recorded=stamp("2026-01-02"),
                )
            ceiling = max(1, sum(t[2] for t in pair) // 4)
            emit("caps", cap, ccy, ceiling, "received", "default")
            if i % 6 == 0:
                emit(
                    "cap_events",
                    "E" + g,
                    cap,
                    "payment",
                    ceiling // 10,
                    first="2025-09-01",
                )
            emit("opinions", "OP" + g, g, "principal", "home", 1, 0, "2026-12-31")
            for j, (o, b, _, until) in enumerate(pair):
                emit(
                    "coverages", g + o, g, o, cap, "principal", 10000, j + 1, last=until
                )
    ps = rows["parties"]
    for i in range(1, len(ps), 6):
        emit(
            "dependencies",
            "D" + ps[i][0],
            ps[i][0],
            ps[i - 1][0],
            "sales",
            72,
            100,
            i % 2,
        )
    for i, subject in enumerate(rows["subjects"][::9]):
        s = subject[0]
        scope = "S" + s
        mode = ("control", "list", "connected")[i % 3]
        emit(
            "perimeters",
            "M" + s,
            scope,
            s,
            s,
            mode,
            "CreditRisk",
            "approved",
            "2026-01-31",
        )
        emit(
            "credit_limits",
            "L" + s,
            scope,
            "",
            "commitment",
            "USD",
            50000000,
            "",
            "CreditRisk",
        )
    for i, (trade, cp, _, book, ccy, when) in enumerate(rows["trades"]):
        net = "N" + trade
        term = (trade, trade, "M" + cp, net, "V" + cp, "Harbor", "home", 10000000, ccy)
        margin = ("E" + trade, net, "A" + trade, ccy, 500, 200, 0)
        emit("trade_terms", *term)
        emit("margin_state", *margin)
        emit("opinions", "OP" + net, net, "netting", "home", 1, 0, "2026-12-31")
        for j, day in enumerate(MONTHS):
            # Separate synthetic observations. Neither value is derived from a positive mark.
            signed = (int(digest([trade, day, seed])[:7], 16) % 200000) - 95000
            value = (trade + day, trade, day, ccy, signed)
            emit("fair_values", *value, first=day, last=day)
            if i % 4:
                ref = digest([term, margin, value])
                emit(
                    "risk_runs",
                    "R" + trade + day,
                    net,
                    "Harbor",
                    ref,
                    "Synthetic-PFE-1",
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
