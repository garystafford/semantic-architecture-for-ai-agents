"""Public business definitions and typed identifiers shared by discovery and plan validation."""

from .contract import reference, require

# Display aliases belong to codes, never to observed customers or realized groupings.
# Membership is taken from the approved, time-specific classification edition.
LABELS = {
    "country": {
        "GB": "United Kingdom",
        "CH": "Switzerland",
        "DE": "Germany",
        "ES": "Spain",
        "FR": "France",
        "IE": "Ireland",
        "NL": "Netherlands",
        "IT": "Italy",
        "HK": "Hong Kong",
        "SG": "Singapore",
        "JP": "Japan",
        "TR": "Türkiye",
        "CA": "Canada",
        "US": "United States",
        "BR": "Brazil",
        "AU": "Australia",
        "ZA": "South Africa",
    },
    "region": {
        "002": "Africa",
        "009": "Oceania",
        "019": "Americas",
        "142": "Asia",
        "150": "Europe",
    },
    "band": {"investment": "Investment grade", "below": "Below investment grade"},
}
ALIASES = {
    "kind": {
        "individual": "person",
        "natural person": "person",
        "corporation": "company",
        "corporate": "company",
    },
    "country": {
        "uk": "GB",
        "usa": "US",
        "united states of america": "US",
        "turkey": "TR",
    },
}


def dimensions(day):
    ref = reference(day)
    return {
        "country": sorted(ref["region"]),
        "region": sorted(set(ref["region"].values())),
        "band": sorted(set(ref["band"].values())),
        "activity": sorted(ref["section"]),
    }


def vocabulary(day):
    return {
        name: {c: LABELS.get(name, {}).get(c, c) for c in codes}
        for name, codes in dimensions(day).items()
    }


def code(field, value, day):
    codes = ["person", "company"] if field == "kind" else dimensions(day)[field]
    require(type(value) in (str, int), "classification code or public label required")
    label = " ".join(str(value).strip().casefold().replace("-", " ").split())
    if label.isdecimal() and field in ("activity", "region"):
        label = label.zfill(3 if field == "region" else 2)
    for c in codes:
        if (
            label in (c.casefold(), LABELS.get(field, {}).get(c, c).casefold())
            or ALIASES.get(field, {}).get(label) == c
        ):
            return c
    raise ValueError(
        "Unknown "
        + field
        + " for this edition. Choose a code from the published vocabulary."
    )


def aggregate_contract(day):
    return {
        "source": "groups",
        "select": {"gross": "$gross_usd"},
        "measures": {"gross": ["sum", "gross"]},
        "filter": "Optional single equality on one public dimension. Use text codes. No group_by, identifiers, individual details, ranking or additional expressions.",
        "dimensions": vocabulary(day),
    }


DEFINITIONS = {
    "kind": "Party type is person or company.",
    "registration": "Legal registration ID. For unspecified registration show both registration and country.",
    "closed": "Accounts already include only active instruments. Do not filter closed to infer activity.",
    "valued": "Valuation date. For a single date filter marks.valued exactly. as_of alone allows all history.",
    "borrower_id": "Lending directory key. Start at borrowers to retain borrowers without facilities or guarantees.",
    "country": "Approved primary country of registration. Use for registration and geographic selection. Missing or competing filings give unknown.",
    "jurisdiction": "Raw directory jurisdiction only. Never a substitute for the approved registration country.",
    "gross_usd": "Certified gross exposure. Unknown when the total cannot be established.",
    "known_usd": "Partial attributed subtotal. Zero here does not prove absence of exposure.",
    "ownership_issue": "Reason no unique ultimate root can be certified.",
    "attribution_issue": "Reason ownership or exposure attribution is incomplete.",
    "share_bp": "Ownership share in basis points. Missing evidence gives null. Do not allocate unless all shares are complete.",
    "overdraft": "Negative balance on a deposit account. Unknown for other products.",
    "obligor": "Local Lending borrower identifier. The legal party identifier is owner.",
    "owner": "Resolved legal party identifier.",
}
RELATIONS = {
    "sureties": "Guarantees for which this subject is the obligor. The link already resolves the local borrower to a party. A group includes its controlled members.",
    "obligations": "Facilities signed as a co-borrower only. Not guarantees.",
    "descendants": "All distinct controlled descendants, including indirect subsidiaries. Bind each predicate about the same subsidiary to that variable.",
    "children": "Directly controlled subsidiaries only.",
    "members": "The parent plus all controlled descendants.",
}

# Identifier domains are independent even if the same string occurs in several systems.
_DOMAINS = {
    "legal party": "party root owner joint_owner reporting_root historical_root investee holder",
    "lending borrower": "obligor borrower_id",
    "banking customer": "cif",
    "risk subject": "subject_id",
    "trading counterparty": "cp_id",
    "facility": "facility",
    "account": "account",
    "guarantee": "guarantee",
    "trade": "trade",
}
ID_TYPES = {
    field: domain for domain, fields in _DOMAINS.items() for field in fields.split()
}


def identifier_domains(expr):
    if isinstance(expr, str) and expr.startswith("$"):
        domain = ID_TYPES.get(expr.rsplit(".", 1)[-1].lstrip("$"))
        return {domain} if domain else set()
    if isinstance(expr, list):
        op = expr[0]
        if op in ("coalesce", "if"):
            return set().union(
                *(identifier_domains(v) for v in expr[1 if op == "coalesce" else 2 :])
            )
        if op in ("first", "min", "max"):
            return identifier_domains(expr[3])
        if op in ("argmin", "argmax"):
            return identifier_domains(expr[4])
    return set()


def check_identifiers(args):
    domains = set().union(*(identifier_domains(v) for v in args))
    require(
        len(domains) <= 1,
        "Different identifier types cannot be compared. Use the resolved owner or the existing relationship. A nested sureties link already matches the obligor.",
    )
