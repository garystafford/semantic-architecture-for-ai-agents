"""Fixed native mappings and publication fingerprints for the separate corporate book."""

import json
from collections import Counter
from contextlib import closing
from pathlib import Path

from ..enterprise.resolve import open_index
from ..enterprise.schema import PARTIES
from ..enterprise.store import FIELDS, SOURCE
from .source import Bank, canonical, digest

SNAPSHOT = "hc_port1"
READER = "hc_port1_"
SEED = 1401
REGISTER = (
    "instrument_key",
    "local_party",
    "ccy",
    "start_day",
    "last_day",
    "early_end",
    "status",
    "source_release",
    "servicing_ref",
)
INVENTORIES = {
    "account_register": ("core", "accounts", "account", "cif", "customers"),
    "facility_register": ("lending", "lines", "line_id", "borrower_id", "borrowers"),
    "guarantee_register": (
        "lending",
        "sureties",
        "guarantee_id",
        "obligor",
        "borrowers",
    ),
    "trade_register": ("trading", "marks", "trade_id", "cp_id", "counterparties"),
}
META = ("review_id", "scale_id", "recorded_at", "status", "supersedes")
EXTENSIONS = {t: (v[0], REGISTER) for t, v in INVENTORIES.items()}
EXTENSIONS["review_events"] = ("risk", META)
KYC = ("parties", "ownership", "registrations", "activities", "disclosures")
TABLES = {
    **{t: "kyc" for t in KYC},
    **{t: SOURCE[t] for t in FIELDS},
    **{t: s for t, (s, _) in EXTENSIONS.items()},
}
KEYS = {
    **{t: ("_id",) for t in KYC},
    **{t: (fields[0],) for t, fields in FIELDS.items()},
    **{t: (fields[0],) for t, (_, fields) in EXTENSIONS.items()},
    "marks": ("trade_id", "mark_date"),
    "fx": ("ccy", "rate_date"),
}


def ensure(ok, reason):
    if not ok:
        raise ValueError(reason)


def unique(rows, *fields):
    out = {}
    for r in rows:
        key = tuple(r[k] for k in fields)
        ensure(all(key), "Empty source key")
        key = key[0] if len(key) == 1 else key
        ensure(out.setdefault(key, r) == r, "Contradictory source key")
    return out


def fingerprints(data):
    ensure(set(data) == set(TABLES), "Incomplete source inventory")
    return {
        t: {
            "source": TABLES[t],
            "count": len(rows),
            "digest": digest(sorted(map(canonical, rows))),
        }
        for t, rows in data.items()
    }


class BookSource(Bank):
    reader = READER

    def __init__(self, folder):
        super().__init__(folder)
        self.name = SNAPSHOT
        self.prefix = "e3_" + SNAPSHOT + "_"

    def collect(self, audit):
        tables = {}
        log = audit["native"] = []
        for t, system in TABLES.items():
            name = self.prefix + t
            if system == "kyc":
                rows = []
                start = None
                while True:
                    query = {} if start is None else {"_id": {"$gt": start}}
                    page = list(self.kyc[name].find(query).sort("_id", 1).limit(3))
                    log.append(
                        {
                            "system": system,
                            "table": name,
                            "after": start,
                            "limit": 3,
                            "keys": [r["_id"] for r in page],
                        }
                    )
                    rows.extend(page)
                    if len(page) < 3:
                        break
                    start = page[-1]["_id"]
            else:
                fields = FIELDS[t] if t in FIELDS else EXTENSIONS[t][1]
                sql = f"SELECT {','.join(fields)} FROM {name}"
                if system == "trading":
                    result = self.trades.query(sql).result_rows
                else:
                    with self.sql[system].cursor() as c:
                        c.execute(sql)
                        result = c.fetchall()
                rows = [dict(zip(fields, vals, strict=True)) for vals in result]
                # Preserve native IDs, amount precision and effective dates.
                rows = json.loads(canonical(rows))
                log.append(
                    {
                        "system": system,
                        "table": name,
                        "query": sql,
                        "keys": [
                            list(k) if isinstance(k, tuple) else k
                            for k in unique(rows, *KEYS[t])
                        ],
                    }
                )
            tables[t] = rows
        audit["fingerprints"] = fingerprints(tables)
        return tables


def links_from_index(folder, data):
    class Index:
        pass

    db = Index()
    db.folder = Path(folder)
    with closing(open_index(db)) as conn:
        links = {
            (d, i): {
                "status": s,
                "party": k,
                "reason": r,
                "candidates": [c["kyc"] for c in json.loads(candidates)],
            }
            for d, i, s, k, r, candidates in conn.execute(
                "SELECT directory,local_id,status,kyc,reason,candidates FROM decisions"
            )
        }
    expected = Counter(
        (t, row[fields[0]]) for t, fields in PARTIES.items() for row in data[t]
    )
    ensure(
        set(expected) == set(links) and all(n == 1 for n in expected.values()),
        "Directory mismatch",
    )
    return links
