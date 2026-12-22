"""Source-owned native schemas and temporal semantics (no generated answers)."""

import calendar
import hashlib
import json
from collections import defaultdict
from datetime import date, timedelta

from esi.enterprise.schema import PARTIES


def canonical(value):
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False
    )


def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def dateplus(day, n):
    return (date.fromisoformat(day) + timedelta(days=n)).isoformat()


def monthend(y, m):
    return date(y, m, calendar.monthrange(y, m)[1]).isoformat()


MONTHS = [monthend(2024 + i // 12, i % 12 + 1) for i in range(11, 25)]
START = "2023-01-01"
OPEN = "9999-12-31"
FIELDS = {}
SOURCE = {}
KEYS = {}


def table(owner, name, fields, key=None):
    SOURCE[name] = owner
    FIELDS[name] = fields.split()
    KEYS[name] = (key or FIELDS[name][0]).split()


for owner, kind in [
    ("core", "customers"),
    ("lending", "borrowers"),
    ("risk", "subjects"),
    ("trading", "counterparties"),
]:
    table(
        owner,
        kind,
        " ".join(PARTIES[kind])
        + " valid_from valid_until recorded bounds authority may_miss",
        PARTIES[kind][0] + " valid_from recorded",
    )
table(
    "kyc",
    "parties",
    "party legal_name aliases jurisdiction registration tax_id postal city formed kind valid_from valid_until recorded",
    "party valid_from recorded",
)
table(
    "kyc",
    "filings",
    "event party role code designation valid_from valid_until recorded approved replaces",
)
table(
    "kyc",
    "edges",
    "edge holder investee right stake_bp valid_from valid_until recorded disputed",
)
table(
    "kyc", "declarations", "event party declared edges valid_from valid_until recorded"
)
table("kyc", "roles", "event party company role valid_from valid_until recorded")
for source, name in [
    ("core", "account"),
    ("lending", "facility"),
    ("lending", "guarantee"),
    ("trading", "trade"),
]:
    table(
        source,
        name + "_register",
        "instrument local currency start end early state bridge recorded",
        "instrument recorded",
    )
table(
    "core",
    "accounts",
    "account cif bridge currency branch product opened closed opening recorded",
    "account recorded",
)
table(
    "core", "holders", "event account cif role share_bp valid_from valid_until recorded"
)
table("core", "branches", "event account branch valid_from valid_until recorded")
table(
    "core",
    "statements",
    "account close_day balance entries credit debit low_seq high_seq recorded",
    "account close_day recorded",
)
table(
    "core",
    "postings",
    "account seq booked value_day delta currency event_type reversal purpose counterparty recorded",
    "account seq recorded",
)
table(
    "lending",
    "lines",
    "facility borrower_id bridge product currency committed maturity spread_bp valid_from valid_until recorded",
    "facility valid_from recorded",
)
table(
    "lending",
    "pledges",
    "pledge asset_type currency valued amount recorded",
    "pledge valued recorded",
)
table("lending", "security", "event facility pledge valid_from valid_until recorded")
table(
    "lending",
    "weights",
    "event facility branch weight_bp authority valid_from valid_until recorded",
)
table(
    "lending",
    "sureties",
    "guarantee obligor currency face form expires recorded",
    "guarantee recorded",
)
table(
    "lending",
    "co_borrowers",
    "event facility borrower_id role valid_from valid_until recorded",
)
table("trading", "trades", "trade cp_id product book currency recorded")
table(
    "trading", "marks", "trade valued currency amount recorded", "trade valued recorded"
)
table(
    "trading",
    "fx",
    "currency quote valued rate_type rate origin recorded",
    "currency quote valued rate_type recorded",
)
table(
    "risk",
    "ratings",
    "review subject_id grade scale effective recorded state replaces outlook",
)
table(
    "risk",
    "limits",
    "policy subject_id scope basis cap currency decision authority valid_from valid_until recorded replaces",
)
INTS = {
    "may_miss",
    "approved",
    "stake_bp",
    "disputed",
    "opening",
    "share_bp",
    "balance",
    "entries",
    "credit",
    "debit",
    "low_seq",
    "high_seq",
    "seq",
    "delta",
    "reversal",
    "committed",
    "spread_bp",
    "amount",
    "weight_bp",
    "face",
    "rate",
    "cap",
}
REGISTERS = (
    "account_register",
    "facility_register",
    "guarantee_register",
    "trade_register",
)
DIRS = {
    "core": "customers",
    "lending": "borrowers",
    "risk": "subjects",
    "trading": "counterparties",
}
COUNTRIES = {
    "150": "GB CH DE ES FR IE NL IT",
    "142": "HK SG JP TR",
    "019": "CA US BR",
    "009": "AU",
    "002": "ZA",
}
DIVISIONS = {
    "C": "10 11 12 13 14 15 16 17 18 19 20 21 22 23 24 25 26 27 28 29 30 31 32 33",
    "D": "35",
    "F": "41",
    "G": "46",
    "H": "49",
    "K": "62",
    "L": "64",
    "R": "86",
}
GRADES = ["CCC", "B", "BB", "BBB", "BBB+", "A"]
RATES = {
    "USD": 10000,
    "GBP": 12700,
    "EUR": 11500,
    "CAD": 7100,
    "AUD": 6500,
    "CHF": 11700,
    "SGD": 7400,
    "HKD": 1280,
}
REFERENCE = {
    "region": COUNTRIES,
    "section": DIVISIONS,
    "band": {"below": "CCC B BB", "investment": "BBB BBB+ A"},
}
EDITIONS = [
    {
        "id": "isic-m49-hc6-2024",
        "valid_from": "2023-01-01",
        "valid_until": "2024-12-31",
        "recorded": "2023-01-01",
        "authority": "ReferenceBoard",
        "approved": True,
    },
    {
        "id": "isic-m49-hc6-2025",
        "valid_from": "2025-01-01",
        "valid_until": OPEN,
        "recorded": "2025-01-01",
        "authority": "ReferenceBoard",
        "approved": True,
    },
]


def edition(day, cut=None, editions=None):
    versions = [
        v
        for v in (EDITIONS if editions is None else editions)
        if v["approved"] and active(v, day, cut or day)
    ]
    require(len(versions) == 1, "missing or ambiguous reference edition")
    return versions[0]["id"]


def reference(day, cut=None):
    version = edition(day, cut)
    mapping = {
        k: {item: v for v, items in d.items() for item in items.split()}
        for k, d in REFERENCE.items()
    }
    if version == EDITIONS[0]["id"]:
        # Synthetic earlier edition lacks the later filing evidence for the unused division.
        mapping["section"].pop("11")
    return mapping


def active(r, day, cut):
    return (
        r.get("valid_from", START) <= day <= r.get("valid_until", OPEN)
        and r.get("recorded", "")[:10] <= cut
    )


def effective(rows, day, cut, keys=()):
    out = {}
    for r in rows:
        if not active(r, day, cut):
            continue
        k = tuple(r[f] for f in keys)
        if k not in out or out[k]["recorded"] < r["recorded"]:
            out[k] = r
        elif out[k]["recorded"] == r["recorded"] and out[k] != r:
            raise ValueError("conflicting versions")
    return list(out.values())


def stamp(day):
    return day + "T20:00:00Z"


def amount(n, rate):
    return (
        None
        if n is None or rate is None
        else (1 if n >= 0 else -1) * ((abs(n) * rate + 500000) // 1000000)
    )


def status(r, day):
    return (
        "cancelled"
        if r["state"] == "cancelled"
        else "future"
        if day < r["start"]
        else "expired"
        if day > (r["early"] or r["end"])
        else "active"
    )


def group(rows, field):
    result = defaultdict(list)
    for row in rows:
        result[row[field]].append(row)
    return result


def catalog():
    return {
        t: {
            "source": SOURCE[t],
            "key": KEYS[t],
            "fields": {f: "integer" if f in INTS else "text" for f in fs},
        }
        for t, fs in FIELDS.items()
    }
