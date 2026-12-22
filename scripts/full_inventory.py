"""Independent source-owner control totals for hc_full1, with no semantic measure imports."""

import json
import os
from collections import Counter, defaultdict
from contextlib import closing
from decimal import ROUND_HALF_UP, Decimal
from time import monotonic

from esi.enterprise.resolve import open_index
from esi.harbor.book_source import ensure
from esi.harbor.full_source import fingerprint, hashed
from esi.harbor.source import DAY, canonical
from scripts.full_release import BOOK, ROOT, Reader


def inventory(db):
    sql = []

    def query(s, statement):
        statement = statement.replace("@", db.prefix)
        entry = {"system": s, "query": statement, "count": 0}
        sql.append(entry)
        if s == "trading":
            with db.trades.query_rows_stream(statement) as rows:
                for r in rows:
                    entry["count"] += 1
                    yield r
        else:
            with db.sql[s].cursor() as cur:
                cur.execute(statement)
                for r in cur:
                    entry["count"] += 1
                    yield r

    with closing(open_index(db)) as idx:
        links = {
            (d, i): k
            for d, i, k in idx.execute("select directory,local_id,kyc from decisions")
        }
    rates = dict(
        query("trading", f"SELECT ccy,usd_per_10000 FROM @fx WHERE rate_date='{DAY}'")
    )
    ensure(len(rates) == sql[-1]["count"] and rates.get("USD") == 10000, "FX mismatch")

    def usd(v, c):
        return int(
            (Decimal(v) * Decimal(rates[c]) / Decimal(10**6)).quantize(
                Decimal(1), rounding=ROUND_HALF_UP
            )
        )

    # This ordinary release has no inactive register entries. Check that fact
    # explicitly so a new release with exclusions cannot silently reuse the check.
    active = f"r.status='active' AND r.start_day<='{DAY}' AND r.last_day>='{DAY}' AND (r.early_end='' OR r.early_end>='{DAY}')"
    totals = Counter()
    keys = set()
    rows = []
    accounts = defaultdict(list)
    parties = set()
    used = set()
    identity = Counter()
    disputes = Counter()
    controls = Counter()

    def add(t, k, parts, party):
        ensure((t, k) not in keys, "Duplicate inventory key")
        keys.add((t, k))
        totals.update(parts)
        rows.append(hashed([t, k, parts, party]))
        if party:
            parties.add(party)
        else:
            identity[t] += sum(parts.values())
            disputes[t] += 1

    for k, ref, ccy, local, balance in query(
        "core",
        f"""
        SELECT r.instrument_key,r.servicing_ref,r.ccy,r.local_party,a.closing_minor
        FROM @account_register r LEFT JOIN @accounts a
        ON a.account=r.instrument_key AND r.local_party=a.cif AND r.servicing_ref=a.loan_ref AND r.ccy=a.ccy
        WHERE {active}""",
    ):
        ensure(balance is not None, "Unmeasurable account")
        used.add(("customers", local))
        accounts[ref].append((ccy, balance, links["customers", local]))
    controls["accounts"] = sql[-1]["count"]
    for k, ref, ccy, local, limit in query(
        "lending",
        f"""
        SELECT r.instrument_key,r.servicing_ref,r.ccy,r.local_party,l.committed_minor
        FROM @facility_register r LEFT JOIN @lines l
        ON l.line_id=r.instrument_key AND l.servicing_ref=r.servicing_ref AND r.local_party=l.borrower_id AND r.ccy=l.currency
        WHERE {active}""",
    ):
        legs = accounts.pop(ref, [])
        ensure(
            limit is not None and legs and all(c == ccy for c, _, _ in legs),
            "Unmeasurable line",
        )
        used.add(("borrowers", local))
        parties_on_contract = {p for _, _, p in legs} | {links["borrowers", local]}
        ensure(len(parties_on_contract - {None}) <= 1, "Contradictory resolved owners")
        party = None if None in parties_on_contract else next(iter(parties_on_contract))
        drawn = usd(sum(n for _, n, _ in legs), ccy)
        add("lines", k, {"drawn": drawn, "undrawn": usd(limit, ccy) - drawn}, party)
    controls["lines"] = sql[-1]["count"]
    ensure(not accounts, "Unpaired accounts")
    for k, ccy, local, amount in query(
        "lending",
        f"""
        SELECT r.instrument_key,r.ccy,r.local_party,g.face_minor
        FROM @guarantee_register r LEFT JOIN @sureties g
        ON g.guarantee_id=r.instrument_key AND r.local_party=g.obligor AND r.ccy=g.currency
        WHERE {active}""",
    ):
        ensure(amount is not None, "Unmeasurable guarantee")
        used.add(("borrowers", local))
        add("sureties", k, {"guarantees": usd(amount, ccy)}, links["borrowers", local])
    controls["sureties"] = sql[-1]["count"]
    for k, ccy, local, trade, value in query(
        "trading",
        f"""
        SELECT r.instrument_key,r.ccy,r.local_party,m.trade_id,m.exposure_minor
        FROM @trade_register AS r LEFT JOIN (SELECT * FROM @marks WHERE mark_date='{DAY}') AS m
        ON r.instrument_key=m.trade_id AND r.local_party=m.cp_id AND r.ccy=m.ccy
        WHERE {active}""",
    ):
        ensure(trade == k and value is not None, "Unmeasurable trade")
        used.add(("counterparties", local))
        add(
            "marks", k, {"derivatives": usd(value, ccy)}, links["counterparties", local]
        )
    controls["marks"] = sql[-1]["count"]
    issued = json.loads((BOOK / "issued.json").read_text())["tables"]
    for name, t in zip(
        [
            "account_register",
            "facility_register",
            "guarantee_register",
            "trade_register",
        ],
        ["accounts", "lines", "sureties", "marks"],
        strict=True,
    ):
        ensure(controls[t] == issued[name]["count"], "Incomplete control population")
    reviewed = {
        ("subjects", i)
        for (i,) in query("risk", "SELECT DISTINCT subject_id FROM @ratings")
    }
    return {
        "queries": sql,
        "active": controls,
        "known_components_usd": totals,
        "book_usd": sum(totals.values()),
        "instrument_digest": fingerprint(rows),
        "identity_unallocated_usd": identity,
        "unattributed": disputes,
        "parties_with_attributed_instruments": len(parties),
        "unresolved_by_usage": dict(
            Counter(
                "product" if k in used else "review" if k in reviewed else "neither"
                for k, v in links.items()
                if not v
            )
        ),
    }


def main():
    os.umask(0o077)
    start = monotonic()
    with Reader(BOOK).open() as db:
        out = inventory(db)
    out["seconds"] = monotonic() - start
    with (ROOT / "independent.json").open("x") as f:
        f.write(canonical(out))
    print({k: v for k, v in out.items() if k != "queries"})


if __name__ == "__main__":
    main()
