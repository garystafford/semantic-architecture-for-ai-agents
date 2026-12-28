"""Book a simulated month of corporate renewals and additional lending at close."""

import os
from collections import Counter, defaultdict

from harbor import credit_catalog
from harbor.contract import FIELDS, KEYS, SOURCE, dateplus, require
from harbor.native import Reader
from harbor.operational import clock, journal

from .credit_bank import score
from .source_event import append, make

PREVIOUS = "2025-12-31"
CLOSE = "2026-01-31"
# A new delivery after the previous close, so its original cutoff remains reproducible.
RECORDED = CLOSE + "T23:59:59.000001Z"
OPERATION = "january-lending"
INPUTS = ("lines", "accounts", "statements")
COLUMNS = FIELDS | credit_catalog.FIELDS
OWNERS = SOURCE | credit_catalog.SOURCE


def originations(data, seed):
    """Determine terms from expiring contracts and prior usage, never a target book total."""
    by_bridge = defaultdict(list)
    for a in data["accounts"]:
        if a["product"] == "servicing":
            by_bridge[a["bridge"]].append(a)
    prior = {
        r["account"]: r["balance"]
        for r in data["statements"]
        if r["close_day"] == PREVIOUS
    }
    # Synthetic assumptions. Short trade lines run off more often than revolvers.
    renewal_pct = {"revolver": 91, "working_capital": 83, "trade_finance": 66}
    for row in sorted(data["lines"], key=lambda r: r["facility"]):
        if not row["valid_from"] <= PREVIOUS <= row["valid_until"]:
            continue
        parent = row["facility"]

        def sample(tag, n, parent=parent):
            return score(seed, parent, CLOSE + tag) % n

        product = row["product"]
        renewing = row["maturity"] < CLOSE
        if renewing:
            if sample("renewal", 100) >= renewal_pct[product]:
                continue
            start = dateplus(row["maturity"], 1)
            size = 90 + sample("new terms", 21)
        else:
            # Independent requests for incremental working capital from existing clients.
            if sample("additional facility", 1000) >= 25:
                continue
            product = "working_capital"
            start = dateplus(PREVIOUS, 1 + sample("signing", 30))
            size = 25 + sample("new size", 51)
        accounts = sorted(by_bridge[row["bridge"]], key=lambda a: a["account"])
        require(
            accounts and all(a["account"] in prior for a in accounts),
            "missing prior statement",
        )
        leg = accounts[0]
        cap = (row["committed"] * size + 50) // 100
        usage = sum(prior[a["account"]] for a in accounts) * 100 // row["committed"]
        utilization = (
            max(0, min(95, usage + sample("use", 21) - 10))
            if renewing
            else sample("draw", 66)
        )
        months = (6, 9, 12) if product == "trade_finance" else (12, 24, 36)
        term = months[sample("term", len(months))]
        end = dateplus(start, term * 365 // 12 - 1)
        yield {
            "facility": ("R" if renewing else "N") + parent,
            "predecessor": parent if renewing else "",
            "borrower": row["borrower_id"],
            "cif": leg["cif"],
            "branch": leg["branch"],
            "currency": row["currency"],
            "product": product,
            "committed": cap,
            "draw": cap * utilization // 100,
            "spread": row["spread_bp"] + sample("spread", 41) - 20,
            "start": start,
            "end": end,
        }


def booking_rows(loans):
    """A new facility has its own obligation, liability, account, and servicing link."""
    records = defaultdict(list)

    def emit(table, *values):
        records[table].append(
            dict(zip(COLUMNS[table], (*values, RECORDED), strict=True))
        )

    for loan in loans:
        f = loan["facility"]
        account, bridge, debt = "A" + f, "B" + f, "O" + f
        borrower, cif, branch = loan["borrower"], loan["cif"], loan["branch"]
        ccy, start, end = loan["currency"], loan["start"], loan["end"]
        emit("facility_register", f, borrower, ccy, start, end, "", "issued", bridge)
        emit(
            "lines",
            f,
            borrower,
            bridge,
            loan["product"],
            ccy,
            loan["committed"],
            end,
            loan["spread"],
            start,
            end,
        )
        emit("weights", "W" + f, f, branch, 10000, "AllocationBoard", start, end)
        emit("obligations", debt, f, borrower, "Harbor", "sole", "P" + f, start, end)
        emit("liabilities", "L" + f, debt, borrower, "sole", start, end)
        for component in ("commitment", "funded", "standby"):
            emit(
                "participations",
                f + component,
                f,
                "Harbor",
                component,
                10000,
                10000,
                0,
                start,
                end,
            )
        emit("account_register", account, cif, ccy, start, end, "", "issued", bridge)
        emit("accounts", account, cif, bridge, ccy, branch, "servicing", start, end, 0)
        emit("holders", "H" + f, account, cif, "owner", 10000, start, end)
        emit("branches", "B" + f, account, branch, start, end)
        emit("servicing", account + debt, account, debt, 10000, start, end)
    return records


def instructions(loans):
    rows = booking_rows(loans)
    parts = [
        [s, OPERATION, OPERATION + "-" + s, OPERATION + "-" + s]
        for s in ("core", "lending")
    ]
    for source, target, revision, event in parts:
        records = [
            {"table": t, "row": r}
            for t in sorted(rows)
            if OWNERS[t] == source
            for r in rows[t]
        ]
        values = {
            "records": records,
            "expected": [
                [t] + [item["row"][k] for k in KEYS.get(t, [COLUMNS[t][0], "recorded"])]
                for item in records
                for t in [item["table"]]
            ],
        }
        if source == "core":
            values["initial_draws"] = {"A" + r["facility"]: r["draw"] for r in loans}
        else:
            values["renewals"] = {
                r["facility"]: r["predecessor"] for r in loans if r["predecessor"]
            }
        yield {
            "source": source,
            "target": target,
            "event": event,
            "revision": revision,
            "change": "batch",
            "actor": "banking-system-simulator",
            "reason": "Monthly loan renewals and new advances",
            "recorded": RECORDED,
            "effective": CLOSE,
            "operation": OPERATION,
            "participants": parts,
            "values": values,
        }


def run(name, *, preview=False):
    require(
        os.environ.get("HARBOR_OPERATIONAL") == "1"
        and name == os.environ["HARBOR_PORTFOLIOS"],
        "operational corporate population required",
    )
    require(
        clock() in (CLOSE + "T23:59:59.000000Z", RECORDED),
        "finish the January simulation first",
    )
    with Reader(name).open({"lending", "core"}) as db:
        data = db.read_cover(0, INPUTS)
        loans = list(originations(data, 1616))
        require(loans, "no loans to book")
        work = list(instructions(loans))
        # Validate both deliveries before the first write. Resume only the identical cycle.
        for req in work:
            history = journal(db, req["source"])
            if history:
                require(
                    len(history) == 1 and history[0]["instruction"] == req,
                    "unexpected corporate source history",
                )
            else:
                make(name, req, history)
    print(
        dict(Counter("renewals" if r["predecessor"] else "new" for r in loans)),
        flush=True,
    )
    if not preview:
        for req in work:
            print(req["source"], append(name, req), flush=True)


if __name__ == "__main__":
    import sys

    require(sys.argv[1:] in ([], ["--preview"]), "use --preview or no arguments")
    run(os.environ["HARBOR_PORTFOLIOS"], preview=bool(sys.argv[1:]))
