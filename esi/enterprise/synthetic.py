"""Synthetic bank snapshot. Only the evaluator receives the labels produced here."""

import itertools
from collections import defaultdict
from datetime import date, timedelta
from random import Random

from .schema import AS_OF, PARTIES

# Synthetic USD per unit, scaled by 10,000. Each currency has two decimal places.
RATES = {
    "USD": 10000,
    "GBP": 12500,
    "EUR": 11000,
    "CAD": 7500,
    "AUD": 6500,
    "CHF": 11500,
    "SGD": 7800,
    "HKD": 1280,
}
OFFICES = {
    "US": (
        "USD",
        "Inc.",
        ["Seattle", "Boston", "Denver", "Atlanta", "Chicago", "Dallas"],
    ),
    "GB": ("GBP", "Ltd", ["Bristol", "Leeds", "Manchester", "London"]),
    "DE": ("EUR", "GmbH", ["Berlin", "Hamburg", "Dresden", "München"]),
    "FR": ("EUR", "SAS", ["Paris", "Lyon", "Strasbourg"]),
    "CA": ("CAD", "Inc.", ["Toronto", "Vancouver", "Montréal"]),
    "AU": ("AUD", "Pty Ltd", ["Sydney", "Melbourne", "Perth"]),
    "CH": ("CHF", "AG", ["Zürich", "Geneva", "Bern"]),
    "SG": ("SGD", "Pte Ltd", ["Singapore"]),
    "HK": ("HKD", "Limited", ["Hong Kong"]),
    "IE": ("EUR", "Ltd", ["Dublin", "Cork", "Galway"]),
    "NL": ("EUR", "BV", ["Utrecht", "Amsterdam", "Rotterdam"]),
    "ES": ("EUR", "SL", ["Sevilla", "Barcelona", "Madrid"]),
}
PREFIX = [
    "Ash",
    "Alder",
    "Bay",
    "Birch",
    "Black",
    "Blue",
    "Briar",
    "Brook",
    "Cedar",
    "Clear",
    "Cloud",
    "Copper",
    "Crest",
    "Crown",
    "Dale",
    "East",
    "Elm",
    "Fair",
    "Field",
    "Fir",
    "Glen",
    "Gold",
    "Grand",
    "Green",
    "Grey",
    "Hawthorn",
    "High",
    "Iron",
    "Lake",
    "Laurel",
    "Maple",
    "Mill",
    "New",
    "North",
    "Oak",
    "Pine",
    "Red",
    "Ridge",
    "River",
    "Rock",
    "Silver",
    "South",
    "Spring",
    "Stone",
    "Summit",
    "Swift",
    "Tide",
    "Vale",
    "West",
    "White",
    "Wild",
    "Willow",
    "Wind",
    "Wood",
]
SUFFIX = [
    "bank",
    "bay",
    "beach",
    "bell",
    "bend",
    "bridge",
    "brook",
    "burg",
    "burn",
    "chester",
    "cliff",
    "coast",
    "crest",
    "cross",
    "dale",
    "dell",
    "field",
    "ford",
    "gate",
    "grove",
    "haven",
    "heath",
    "hill",
    "hollow",
    "hurst",
    "land",
    "leaf",
    "line",
    "meadow",
    "mill",
    "mont",
    "moor",
    "park",
    "point",
    "port",
    "ridge",
    "rock",
    "shore",
    "side",
    "spring",
    "stone",
    "vale",
    "view",
    "water",
    "way",
    "well",
    "wick",
    "wood",
    "worth",
]
SECTORS = [
    "Energy",
    "Materials",
    "Industrial",
    "Marine",
    "Food",
    "Textiles",
    "Aerospace",
    "Pharma",
    "Capital",
    "Construction",
    "Retail",
    "Packaging",
    "Mining",
    "Chemical",
    "Transport",
    "Software",
]
ROLES = [
    "Logistics",
    "Services",
    "Operations",
    "Leasing",
    "Trading",
    "Distribution",
    "Networks",
    "Ventures",
    "Engineering",
    "Technology",
    "Treasury",
    "Properties",
    "Exports",
    "Finance",
    "Equipment",
    "Research",
    "Components",
    "Supply",
    "Manufacturing",
    "Procurement",
]
MERIDIAN = [
    # name, country, immediate parent, relation, drawn, undrawn, derivatives, guarantees in $100k
    ("Meridian Global Holdings", "GB", None, None, 850, 300, 140, 80),
    ("Meridian Logistics", "US", 0, "control", 400, 150, 80, 100),
    ("Meridian Components", "DE", 1, "control", 242, 126, 84, 48),
    ("Meridian Ventures", "CA", 0, "minority", 900, 50, 70, 90),
    ("Meridian Freight Services", "GB", 1, "control", 200, 50, 20, 0),
    ("Meridian Treasury", "IE", 0, "control", 150, 100, 60, 40),
    ("Meridian Pacific Trading", "SG", 3, "control", 100, 20, 40, 0),
    ("Meridian Legacy Distribution", "US", 0, "divested", 210, 90, 0, 20),
]
# Two businesses share a trading alias, city, and postcode.
SPECIAL = [
    ("Meridian Global Holdings Ltd", "IE"),
    ("Mariner Distribution Ltd", "GB"),
    ("Mariner Distribution Limited", "GB"),
    ("Meridian Global Holding Inc.", "US"),
]


def key(rng, prefix):
    return f"{prefix}{rng.getrandbits(64):016X}"


def split(rng, total, n):
    cuts = [0, *sorted(rng.sample(range(1, total), n - 1)), total]
    return [b - a for a, b in itertools.pairwise(cuts)]


def country_post(rng, cc):
    n = rng.randrange(10000, 99999)
    if cc == "GB":
        return f"BS{rng.randint(1, 9)} {n % 10}XZ"
    if cc == "CA":
        return f"M{n % 10}A {n // 10 % 10}L{n // 100 % 10}"
    if cc in ("AU", "CH"):
        return str(n)[:4]
    if cc == "SG":
        return str(n * 10)
    if cc == "HK":
        return ""
    if cc == "IE":
        return f"D{n % 100:02} X{n // 100}"
    if cc == "NL":
        return f"{n // 10} AB"
    return str(n)


def companies(rng, g, *, division_size=None):
    brand = rng.choice(PREFIX) + rng.choice(SUFFIX)
    sector = rng.choice(SECTORS)
    size = rng.choices([1, 2, 3, 4, 5, 6, 8, 12, 18], [9, 18, 17, 17, 13, 10, 8, 5, 3])[
        0
    ]
    size = len(MERIDIAN) if g == 0 else (len(SPECIAL) if g == 1 else size)
    home = rng.choice(list(OFFICES))
    if division_size is None:
        roles = rng.sample(ROLES, size - 1)
    else:
        # A multinational division can have several regional operating companies.
        size = division_size
        regions = (
            "Global",
            "Asia",
            "Pacific",
            "North",
            "South",
            "Americas",
            "Europe",
            "Western",
            "Eastern",
            "Central",
            "EMEA",
            "Atlantic",
            "International",
        )
        roles = rng.sample([f"{r} {job}" for r in regions for job in ROLES], size - 1)
        depth = rng.randint(5, 9)
    people = []
    scale = rng.choice([1, 2, 3, 5, 10, 25])
    for i in range(size):
        cc = home if not i or rng.random() < 0.48 else rng.choice(list(OFFICES))
        parent = rng.randrange(i) if i else None
        kind = (
            rng.choices(["control", "minority", "divested"], [79, 16, 5])[0]
            if i
            else None
        )
        if division_size is not None and 0 < i <= depth:
            # Non-controlling and divested branches still occur outside the spine.
            parent, kind = i - 1, "control"
        name = f"{brand} {sector} {roles[i - 1] if i else 'Holdings'} {OFFICES[cc][1]}"
        if g == 0:
            name, cc, parent, kind, *amounts = MERIDIAN[i]
        elif g == 1:
            name, cc = SPECIAL[i]
        city = rng.choice(OFFICES[cc][2])
        post = country_post(rng, cc)
        if cc == "GB":
            post = {"Bristol": "BS", "Leeds": "LS", "Manchester": "M", "London": "SW"}[
                city
            ] + post[2:]
        if cc == "CA":
            post = {"Toronto": "M", "Vancouver": "V", "Montréal": "H"}[city] + post[1:]
        if g == 1 and i in (1, 2):
            city, post = "Bristol", "BS1 2XZ"
        base = name.rsplit(" ", 1)[0]
        aliases = [
            name.replace("Holdings", "Hldgs")
            .replace("Logistics", "Logix")
            .replace("Components", "Parts"),
            base + " International" if g else name + " Ltd",
        ]
        if cc == "DE" and g > 1 and i:
            aliases.append(f"{brand} Geschäftsdienste GmbH")
        if cc == "FR" and g > 1 and i:
            aliases.append(f"Société {brand} {roles[i - 1]}")
        if g == 0 and not i:
            aliases = [
                "Meridian Global Holdings plc",
                "Meridian Worldwide Group",
                "MGH Treasury Services",
            ]
        if g == 1 and i in (1, 2):
            aliases = ["Mariner Distribution", "Mariner Distro"]
        if g > 1 and i and rng.random() < 0.27:
            aliases.append(name)
            name = (
                rng.choice(PREFIX)
                + rng.choice(SUFFIX)
                + " "
                + roles[i - 1]
                + " "
                + OFFICES[cc][1]
            )
        reg = f"{rng.randrange(10000000, 99999999)}"
        if (g, i) in [(0, 0), (1, 0)]:
            reg = "07482931"
        if g:
            amount = scale * rng.randint(10, 160)
            debt = amount if rng.random() < 0.8 or not i else 0
            amounts = [
                debt,
                rng.randint(1, amount) if debt else 0,
                rng.randint(1, amount) if rng.random() < 0.58 else 0,
                rng.randint(1, amount) if rng.random() < 0.34 else 0,
            ]
        on_book = parent is None or (people[parent]["member"] and kind == "control")
        owner = {
            "_id": key(rng, "K"),
            "legal_name": name,
            "jurisdiction": cc,
            "registration": reg,
            "tax_id": f"{cc}{rng.randrange(100000000, 999999999)}",
            "aliases": sorted(set(aliases) - {name}),
            "address": {
                "city": city,
                "postal": post,
                "line": f"{rng.randint(2, 900)} {brand} {rng.choice(['Road', 'Park', 'Plaza', 'Way'])}",
            },
            "incorporated": str(
                date(1965, 1, 1) + timedelta(days=rng.randrange(19500))
            ),
            "is_parent": not i,
            "industry": sector if g else "Transport",
            "kyc_review": str(AS_OF - timedelta(days=rng.randint(1, 1500))),
        }
        people.append(
            {
                "owner": owner,
                "member": on_book,
                "parent": parent,
                "kind": kind,
                "amounts": [v * 100000 for v in amounts],
            }
        )
    return people


def directory_row(rng, table, party, other, case):
    ident = key(
        rng,
        {"customers": "C", "borrowers": "B", "counterparties": "D", "subjects": "R"}[
            table
        ],
    )
    name, cc, reg, tax, post, formed, city = (
        party["legal_name"],
        party["jurisdiction"],
        party["registration"],
        party["tax_id"],
        party["address"]["postal"],
        party["incorporated"],
        party["address"]["city"],
    )
    if case == "alias":
        name = rng.choice(party["aliases"] or [name])
    if case == "stale":
        name = name.replace("Holdings", "Group").replace("Trading", "Trade")
    if case == "conflict":
        tax = other["tax_id"]
    elif case == "orphan":
        name, reg, tax, formed, post = "Dormant " + ident[-6:], "", "", "", ""
    elif case == "ambiguous":
        name, reg, tax, formed = "MARINER DISTRIBUTION", "", "", ""
    elif case == "thin":
        reg = tax = formed = post = ""
    elif case == "typo":
        name = name[:3] + name[4:]
        reg = tax = ""
    elif case == "stale":
        reg = tax = ""
        post = ""
    elif case == "alias":
        reg = tax = ""
    elif case == "tax_only":
        reg = ""
    elif case == "reg_only":
        tax = ""
    elif case == "bad_registration":
        reg = "9" + reg[:-1]
    if table == "counterparties" and case in ("reg_only", "both"):
        name = name[:25]
    if rng.random() < 0.70:
        name = (
            name.upper()
            .replace("HOLDINGS", "HLDGS")
            .replace("INTERNATIONAL", "INTL")
            .replace(" LIMITED", " LTD")
            .replace(" SERVICES", " SVCS")
        )
    if reg and rng.random() < 0.5:
        reg = reg[:3] + "-" + reg[3:]
    if tax and rng.random() < 0.4:
        tax = tax[:2] + " " + tax[2:]
    if case in ("both", "reg_only", "tax_only") and rng.random() < 0.32:
        formed = ""
    if case == "typo":
        post = post.replace(" ", "").lower()
    if case == "stale":
        age = rng.randint(760, 1600)
    else:
        age = rng.randint(0, 500)
    return dict(
        zip(
            PARTIES[table],
            (
                ident,
                name,
                cc,
                reg,
                tax,
                post,
                formed,
                city,
                str(AS_OF - timedelta(days=age)),
            ),
        )
    )


def local(usd, ccy):
    # Local minor units. USD whole-dollar round trips are exact at this scale.
    return (usd * 1000000 + RATES[ccy] // 2) // RATES[ccy]


def group(g, seed=42, *, observe=None, division_size=None, issue=None):
    rng = Random(f"esi3/{seed}/{g}")
    rows = defaultdict(list)
    if division_size is not None and (g < 2 or not 2 <= division_size <= 250):
        raise ValueError("A division needs 2–250 companies and a non-anchor group")
    people = companies(rng, g, division_size=division_size)
    labels = []
    assets = []
    for _ in range(max(2, len(people) // 2)):
        assets.append(
            (
                key(rng, "P"),
                rng.choice(list(RATES)),
                50_000_000 if not g else rng.randrange(1, 300) * 100_000,
            )
        )
    used = set()
    scope = set()
    limit = 250_000_000 if g == 0 else rng.randint(8, 100) * 1_000_000
    for i, entry in enumerate(people):
        p = entry["owner"]
        k = p["_id"]
        rows["parties"].append(p)
        if i:
            kind = entry["kind"]
            rows["ownership"].append(
                {
                    "_id": key(rng, "E"),
                    "holder": people[entry["parent"]]["owner"]["_id"],
                    "investee": k,
                    "right": "minority" if kind == "minority" else "control",
                    "stake_bp": (
                        rng.randint(500, 4800)
                        if kind == "minority"
                        else rng.choice([5100, 6700, 7500, 10000])
                    ),
                    "valid_from": "2020-01-01",
                    "valid_until": "2024-08-01" if kind == "divested" else "",
                }
            )
        clients = {}
        drawn, undrawn, deriv, guarantee = entry["amounts"]
        nfac = rng.choices([1, 2, 3, 4], [53, 28, 14, 5])[0] if drawn else 0
        npos = rng.randint(1, 9) if deriv else 0
        if g == 0 and i == 0:
            nfac, npos = 3, 5
        for table in PARTIES:
            if table == "customers" and not drawn:
                continue
            if table == "borrowers" and not (drawn or guarantee):
                continue
            if table == "counterparties" and not deriv:
                continue
            copies = (
                2
                if rng.random() < 0.09 or (g == i == 0 and table == "customers")
                else 1
            )
            clients[table] = []
            for copy in range(copies):
                case = rng.choices(
                    [
                        "both",
                        "reg_only",
                        "tax_only",
                        "alias",
                        "typo",
                        "thin",
                        "bad_registration",
                        "conflict",
                        "stale",
                    ],
                    [25, 24, 18, 13, 7, 3, 3, 2, 5],
                )[0]
                if g == 0:
                    case = ("alias", "reg_only", "tax_only", "typo")[
                        (i + list(PARTIES).index(table) + copy) % 4
                    ]
                    if i == 0 and table == "subjects":
                        case = "both"
                if g == 1 and i in (1, 2):
                    case = "ambiguous" if table == "subjects" else "reg_only"
                if case == "conflict" and len(people) < 2:
                    case = "bad_registration"
                r = directory_row(
                    rng, table, p, people[(i + 1) % len(people)]["owner"], case
                )
                if observe is not None:
                    # Optional synthetic evidence feed. No KYC key, labels or defect type.
                    observe(
                        table,
                        r[PARTIES[table][0]],
                        p["jurisdiction"],
                        p["registration"],
                        p["tax_id"],
                    )
                rows[table].append(r)
                client_id = r[PARTIES[table][0]]
                clients[table].append(client_id)
                labels.append((table, client_id, k, case))

        def client(table, j=0, clients=clients):
            return clients[table][j % len(clients[table])]

        home = OFFICES[p["jurisdiction"]][0]

        def currency(home=home):
            return rng.choice([home, home, "USD", rng.choice(list(RATES))])

        if nfac:
            for j, (bal, free) in enumerate(
                zip(split(rng, drawn, nfac), split(rng, undrawn, nfac))
            ):
                ccy = currency()
                contract = key(rng, "F")
                bridge = key(rng, "LN")
                asset = (
                    assets[(i // 2) % len(assets)]
                    if g
                    else assets[0 if i in (0, 1, 4) else 1]
                )
                used.add(asset)
                if entry["member"]:
                    scope.add(asset)
                product_type = rng.choice(
                    ["revolver", "working_capital", "trade_finance"]
                )
                maturity = f"{rng.randint(2026, 2032)}-06-30"
                if issue:
                    issue(
                        "facility_register",
                        contract,
                        client("borrowers", j),
                        ccy,
                        bridge,
                        p["incorporated"],
                        maturity,
                    )
                spread = rng.randrange(60, 610)
                if not issue:
                    rows["lines"].append(
                        {
                            "line_id": contract,
                            "borrower_id": client("borrowers", j),
                            "servicing_ref": bridge,
                            "currency": ccy,
                            "committed_minor": local(bal + free, ccy),
                            "pledge_id": asset[0],
                            "product": product_type,
                            "maturity": maturity,
                            "spread_bp": spread,
                        }
                    )
                for l, amount in enumerate(
                    split(rng, local(bal, ccy), rng.choice([1, 1, 1, 2, 3]))
                ):
                    account = key(rng, "A")
                    branch = rng.choice(OFFICES[p["jurisdiction"]][2])
                    opened = str(
                        max(
                            date.fromisoformat(p["incorporated"]),
                            date(2011, 1, 1) + timedelta(days=rng.randrange(4300)),
                        )
                    )
                    if issue:
                        issue(
                            "account_register",
                            account,
                            client("customers", j + l),
                            ccy,
                            bridge,
                            opened,
                            maturity,
                        )
                    count = rng.randint(12, 54)
                    if not issue:
                        rows["accounts"].append(
                            {
                                "account": account,
                                "cif": client("customers", j + l),
                                "loan_ref": bridge,
                                "ccy": ccy,
                                "closing_minor": amount,
                                "branch": branch,
                                "opened": opened,
                                "entry_count": count,
                            }
                        )
        if guarantee:
            for j, v in enumerate(split(rng, guarantee, rng.choice([1, 1, 2]))):
                ccy = currency()
                guarantee_id = key(rng, "G")
                form = rng.choice(["payment", "performance", "standby"])
                expires = f"{rng.randint(2026, 2030)}-09-30"
                if issue:
                    issue(
                        "guarantee_register",
                        guarantee_id,
                        client("borrowers", j),
                        ccy,
                        "",
                        p["incorporated"],
                        expires,
                    )
                if not issue:
                    rows["sureties"].append(
                        {
                            "guarantee_id": guarantee_id,
                            "obligor": client("borrowers", j),
                            "currency": ccy,
                            "face_minor": local(v, ccy),
                            "form": form,
                            "expires": expires,
                        }
                    )
        if npos:
            for j, v in enumerate(split(rng, deriv, npos)):
                ccy = currency()
                trade = key(rng, "T")
                product = rng.choice(
                    [
                        "FX forward",
                        "interest rate swap",
                        "equity option",
                        "commodity swap",
                    ]
                )
                book = rng.choice(["NYC", "LDN", "HKG"])
                if issue:
                    issue(
                        "trade_register",
                        trade,
                        client("counterparties", j),
                        ccy,
                        "",
                        "2025-01-01",
                        "2026-12-31",
                    )
                for mark in ("2025-11-28", str(AS_OF)):
                    amt = (
                        v
                        if mark == str(AS_OF)
                        else max(0, v + rng.randint(-100000, 100000))
                    )
                    if not issue:
                        rows["marks"].append(
                            {
                                "trade_id": trade,
                                "cp_id": client("counterparties", j),
                                "mark_date": mark,
                                "product": product,
                                "ccy": ccy,
                                "exposure_minor": local(amt, ccy),
                                "book": book,
                            }
                        )
        rating_age = 560 if not g and i == 2 else rng.randint(7, 550)
        for offset in (365, 0):
            review = key(rng, "V")
            grade = rng.choice(["A", "BBB+", "BBB", "BB", "B", "CCC"])
            outlook = rng.choice(["stable", "negative", "positive"])
            if not issue:
                rows["ratings"].append(
                    {
                        "review_id": review,
                        "subject_id": client("subjects"),
                        "effective": str(AS_OF - timedelta(days=rating_age + offset)),
                        "grade": grade,
                        "outlook": outlook,
                    }
                )
        if i == 0:
            for start, end, amount in [
                ("2022-01-01", "2025-06-30", limit * 9 // 10),
                ("2025-07-01", "2026-06-30", limit),
            ]:
                rows["ceilings"].append(
                    {
                        "policy_id": key(rng, "L"),
                        "subject_id": client("subjects"),
                        "valid_from": start,
                        "valid_until": end,
                        "cap_usd": amount,
                    }
                )
    for asset, ccy, value in sorted(used):
        rows["pledges"].append(
            {
                "pledge_id": asset,
                "ccy": ccy,
                "appraised_minor": local(value, ccy),
                "asset_type": rng.choice(
                    ["property", "inventory", "receivables", "deposit"]
                ),
                "valued_on": str(AS_OF - timedelta(days=rng.randint(1, 600))),
            }
        )
    if g == 0:
        for currency_code, rate in RATES.items():
            rows["fx"].append(
                {"ccy": currency_code, "rate_date": str(AS_OF), "usd_per_10000": rate}
            )
    if g % 7 == 1:
        table = rng.choice(list(PARTIES))
        orphan = directory_row(rng, table, p, p, "orphan")
        rows[table].append(orphan)
        labels.append((table, orphan[PARTIES[table][0]], None, "orphan"))
    members = [e for e in people if e["member"]]
    gold = {
        "root": people[0]["owner"]["_id"],
        "members": sorted(e["owner"]["_id"] for e in members),
        "totals": [sum(e["amounts"][i] for e in members) for i in range(4)],
        "limit": limit,
        "assets": sum(x[2] for x in scope),
    }
    return rows, labels, gold


def postings(account, seed):
    rng = Random(f"{seed}:{account['account']}")
    n = account["entry_count"]
    # Fixed snapshot, irregular booking days, varying activity by account.
    days = sorted(rng.sample(range(1096), n))
    balance = 0
    closing = account["closing_minor"]
    for i, day in enumerate(days, 1):
        amount = closing if i == n else rng.randint(1, max(1, closing - 1))
        if closing == 1:
            amount = 1 if (n - i) % 2 == 0 else 0
        if amount == balance and i != n:
            amount = 0
        yield (
            account["account"],
            i,
            date(2023, 1, 1) + timedelta(days=day),
            amount - balance,
        )
        balance = amount
