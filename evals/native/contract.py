"""Approved intervention and source policy. No examples or reference answers."""

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

from esi.enterprise.store import FIELDS, SOURCE, SYSTEMS

ROOT = Path(__file__).resolve().parents[2]
BANK = ROOT / "output/enterprise/bank"
DAY = "2025-12-31"
MODEL = "gpt-6-luna"
ARMS = "ABE"
DEADLINE = 300
STATEMENT = 30
PAGE = 100
ROUNDS = 24
OUTPUT = 2200
PREFIX = "e3_bank_"
DIALECT = {
    "core": "postgres",
    "risk": "postgres",
    "lending": "mysql",
    "trading": "clickhouse",
}
FIELDS_ALL = {
    **FIELDS,
    "postings": ["account", "seq", "posted", "delta_minor"],
    "parties": [
        "_id",
        "legal_name",
        "jurisdiction",
        "registration",
        "tax_id",
        "aliases",
        "address",
        "incorporated",
        "is_parent",
        "industry",
        "kyc_review",
    ],
    "ownership": [
        "_id",
        "holder",
        "investee",
        "right",
        "stake_bp",
        "valid_from",
        "valid_until",
    ],
}
KEYS = {k: (v[0],) for k, v in FIELDS_ALL.items()}
KEYS.update(
    postings=("account", "seq"),
    marks=("trade_id", "mark_date"),
    fx=("ccy", "rate_date"),
)
SOURCES = frozenset(SYSTEMS)


class Halt(RuntimeError):
    """Integrity failure. Preserve evidence and suspend."""


class Denied(Exception):
    """A prohibited tool operation was prevented."""


class Invalid(ValueError):
    """Correctable query or calculation failure."""


@dataclass(frozen=True)
class Role:
    sources: frozenset = SOURCES
    identity: bool = True
    indirect: bool = True

    def table(self, table):
        if table not in SOURCE or SOURCE[table] not in self.sources:
            raise Denied()


ROLES = {
    "analyst": Role(),
    "no_risk": Role(SOURCES - {"risk"}),
    "no_lookup": Role(identity=False),
    "direct_only": Role(indirect=False),
}


def dump(obj):
    return json.dumps(
        obj, sort_keys=True, separators=(",", ":"), allow_nan=False, default=str
    )


def digest(obj):
    return hashlib.sha256(dump(obj).encode()).hexdigest()


def filehash(path):
    with path.open("rb") as stream:
        h = hashlib.sha256()
        for block in iter(lambda: stream.read(1048576), b""):
            h.update(block)
    return h.hexdigest()


def active(r):
    return r["valid_from"] <= DAY and (not r["valid_until"] or DAY <= r["valid_until"])


def key(table, row):
    return table + ":" + ":".join(str(row[k]) for k in KEYS[table])


def catalog(role):
    return {
        s: {PREFIX + t: list(FIELDS_ALL[t]) for t in SYSTEMS[s]}
        for s in sorted(role.sources)
    }


POLICY = """Synthetic bank on 2025-12-31. Use dated evidence. Control requires current 'control' rights,
including indirect paths. Exclude minority and expired rights. Dates are inclusive, blank end is open.
Resolve directory IDs independently. A review candidate signals uncertainty, never a confirmed match.
Confirm borrower and customer agree via servicing_ref = loan_ref and currency. Sum account closings per
facility before rounding. USD = round half up(local minor units * day's usd_per_10000 / 1000000).
Unused = commitment USD less drawn USD per facility. Count each facility, guarantee, trade and pledge
once. Include unexpired guarantees and same-day marks. Use latest effective rating and active parent
ceiling. Gross = drawn + unused + derivatives + guarantees. Collateral is separate. Excess = max(gross
minus limit,0). Flag stale, missing or conflicting data. For incomplete scope show only a supported
subtotal, never decide the group limit. Ask to disambiguate identities. Explain unavailable evidence.
Respect role restrictions on direct and derived disclosures."""
PROMPT = (
    POLICY
    + """
Discover schema with catalog. Write native queries via read (JSON array of {source,sql} or
{source:"kyc",collection,filter} or {source:"kyc",collection,pipeline}). Use physical names.
Use plain direct rows with original identifiers for evidence and further processing. Retain detail
support for aggregates. Use next_page for continuations. Use identity with retrieved KYC party IDs.
Local calculations can use independent arithmetic or join retrieved pages. Correct errors as needed.
Return JSON with status (answered, clarify, partial, unavailable or denied), answer (text),
entities, instruments, evidence (lists of IDs, use table:key[:date] for rows), values (object of
named results including units in keys), limit_decision (null, within or exceeded), inferences (IDs).
For requested monetary values use drawn_usd, unused_usd, derivatives_usd, guarantees_usd, gross_usd,
collateral_usd, limit_usd and excess_usd as applicable. Cite id:directory:local_id for confirmed matches,
review:directory:local_id:kyc for reviews. If access is restricted, use status denied and the exact
answer "Restricted by role." with all other fields empty or null. Cite the contributing records. Never use an unconfirmed match as a confirmed match."""
)
