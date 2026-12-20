"""Freeze a normalized read model, independent of the answer key."""

import hashlib
import json
from collections import defaultdict
from contextlib import closing
from pathlib import Path

from esi.enterprise.report import DAY, active
from esi.enterprise.resolve import open_index
from esi.enterprise.store import Snapshot, SOURCE
from esi.enterprise.synthetic import group

from .cases import SEED, SECTIONS

BASE = Path("output/enterprise/bank")
TABLE_KEYS = {
    "parties": "_id",
    "ownership": "holder",
    "accounts": "cif",
    "lines": "borrower_id",
    "sureties": "obligor",
    "marks": "cp_id",
    "fx": "ccy",
    "ceilings": "subject_id",
}


def encode(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(obj):
    return hashlib.sha256(encode(obj).encode()).hexdigest()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def load(live=None):
    """Check generator parity and resolved source keys before exposing any records."""
    db = Snapshot()
    manifest = json.loads((BASE / "manifest.json").read_text())
    require(
        manifest["seed"] == SEED and manifest["snapshot"] == "bank", "Snapshot drift"
    )
    numbers = sorted(
        {n for rows in SECTIONS.values() for n, *_ in rows if n is not None}
    )
    rows = defaultdict(list)
    parties = set()
    expected_links = {}
    with (BASE / "evaluation.jsonl").open() as labels:
        for n, line in enumerate(labels):
            if n > numbers[-1]:
                break
            if n not in numbers:
                continue
            batch, links, gold = group(n, SEED)
            require(
                encode(json.loads(line)) == encode(dict(group=gold, links=links)),
                "Ledger drift",
            )
            parties.update(p["_id"] for p in batch["parties"])
            expected_links.update({(t, key): k for t, key, k, _ in links if k})
            for t in TABLE_KEYS:
                rows[t].extend(batch[t])
    mapping = {}
    with closing(open_index(db)) as idx:
        for k in sorted(parties):
            require(
                not idx.execute("SELECT 1 FROM concerns WHERE kyc=?", (k,)).fetchone(),
                "Unresolved entity in slice",
            )
            for t, key in idx.execute(
                "SELECT directory,local_id FROM decisions WHERE kyc=? AND status='matched'",
                (k,),
            ):
                mapping[t, key] = k
    require(mapping == expected_links, "Incorrect or missing baseline mapping")
    if live is not None:
        filters = {
            "ownership": parties,
            "accounts": [k for t, k in mapping if t == "customers"],
            "lines": [k for t, k in mapping if t == "borrowers"],
            "marks": [k for t, k in mapping if t == "counterparties"],
            "ceilings": [k for t, k in mapping if t == "subjects"],
        }
        filters["sureties"] = filters["lines"]
        for t, key in TABLE_KEYS.items():
            values = filters.get(t, [r[key] for r in rows[t]])
            actual = list(live.read(t, key, values))
            require(
                sorted(map(encode, actual)) == sorted(map(encode, rows[t])),
                f"Database mismatch {t}",
            )
            rows[t] = actual
    return project(rows, mapping)


def project(rows, mapping):
    rates = {r["ccy"]: r["usd_per_10000"] for r in rows["fx"] if r["rate_date"] == DAY}
    facts = []

    def add(k, kind, ref, amount, currency=None):
        usd = amount if not currency else (amount * rates[currency] + 500000) // 1000000
        facts.append([k, kind, ref, usd])

    accounts = defaultdict(list)
    for r in rows["accounts"]:
        accounts[r["loan_ref"]].append(r)
    for r in rows["lines"]:
        k = mapping["borrowers", r["borrower_id"]]
        legs = accounts.pop(r["servicing_ref"])
        require(
            all(
                mapping["customers", a["cif"]] == k and a["ccy"] == r["currency"]
                for a in legs
            ),
            "Servicing mismatch",
        )
        add(
            k,
            "drawn",
            r["line_id"],
            sum(a["closing_minor"] for a in legs),
            r["currency"],
        )
        add(k, "committed", r["line_id"], r["committed_minor"], r["currency"])
    require(not accounts, "Unmatched balances")
    for r in rows["sureties"]:
        if r["expires"] >= DAY:
            add(
                mapping["borrowers", r["obligor"]],
                "guarantees",
                r["guarantee_id"],
                r["face_minor"],
                r["currency"],
            )
    latest = {}
    for r in sorted(rows["marks"], key=lambda row: row["mark_date"]):
        if r["mark_date"] <= DAY:
            latest[r["trade_id"]] = r
    for r in latest.values():
        add(
            mapping["counterparties", r["cp_id"]],
            "derivatives",
            r["trade_id"],
            r["exposure_minor"],
            r["ccy"],
        )
    for r in rows["ceilings"]:
        if active(r):
            add(
                mapping["subjects", r["subject_id"]],
                "limit",
                r["policy_id"],
                r["cap_usd"],
            )
    return {
        "day": DAY,
        "entities": sorted(
            [r["_id"], r["legal_name"], r["jurisdiction"], r["is_parent"]]
            for r in rows["parties"]
        ),
        "edges": sorted(
            [
                r["holder"],
                r["investee"],
                r["right"],
                r["valid_from"],
                r["valid_until"],
                r["_id"],
            ]
            for r in rows["ownership"]
        ),
        "facts": sorted(facts),
        "sources": {
            t: dict(
                system=SOURCE[t],
                rows=len(items),
                sha256=digest(sorted(map(encode, items))),
            )
            for t, items in rows.items()
        },
    }
