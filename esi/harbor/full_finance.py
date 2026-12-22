"""Apply the same financial RDF and SHACL rules in disjoint instrument batches."""

from collections import Counter, defaultdict, deque
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context

from .book_finance import value_book
from .book_source import INVENTORIES, ensure
from .full_source import FULL


def batches(db, links, audit, save, *, size=1250):
    fx = list(db.rows("fx", audit))
    audit["rates"] = fx
    # Limits have no role in the gross measure. Verify their complete release
    # and local subjects without imposing a limit requirement on the book.
    for r in db.rows("ceilings", audit):
        ensure(("subjects", r["subject_id"]) in links, "Unaccounted limit subject")
    assets = {r["pledge_id"]: r for r in db.rows("pledges", audit)}
    accounts = defaultdict(list)
    observed_accounts = {}
    # Account and facility rows are partitioned by the register bridge. Never
    # partition them by resolved owner, which could discard disputed accounts.
    for name, (_, table, key, _, directory) in INVENTORIES.items():
        issued = {}
        seen_refs = set()
        for row in db.rows(name, audit):
            ident = row["instrument_key"]
            ensure(ident not in issued, "Duplicate instrument")
            issued[ident] = row
            save(name, row)
            if table == "lines":
                ref = row["servicing_ref"]
                ensure(ref and ref not in seen_refs, "Repeated servicing reference")
                seen_refs.add(ref)
        observed = defaultdict(list)
        for obs in db.rows(table, audit):
            ident = obs[key]
            ensure(ident in issued, "Observation outside inventory")
            observed[ident].append(obs)
        if table == "accounts":
            observed_accounts = observed
            for row in issued.values():
                accounts[row["servicing_ref"]].append(row)
            continue
        data = defaultdict(list, fx=fx)
        subset = {}
        pledges = {}
        for ident, r in issued.items():
            data[name].append(r)
            local = (directory, r["local_party"])
            ensure(local in links, "Missing directory key")
            subset[local] = links[local]
            rows = observed.pop(ident, [])
            data[table].extend(rows)
            if table == "lines":
                for item in rows:
                    k = item["pledge_id"]
                    ensure(k in assets, "Unknown collateral")
                    pledges[k] = assets[k]
                for a in accounts.pop(r["servicing_ref"], []):
                    data["account_register"].append(a)
                    local = ("customers", a["local_party"])
                    ensure(local in links, "Missing servicing party")
                    subset[local] = links[local]
                    data["accounts"].extend(
                        observed_accounts.pop(a["instrument_key"], [])
                    )
            if len(data[name]) >= size:
                data["pledges"] = list(pledges.values())
                yield data, subset
                data = defaultdict(list, fx=fx)
                subset = {}
                pledges = {}
        if data[name]:
            data["pledges"] = list(pledges.values())
            yield data, subset
        if table == "lines":
            ensure(not accounts and not observed_accounts, "Unlinked servicing account")
            del assets
        ensure(not observed, "Unaccounted observations")
        del issued, observed


def evaluate(batch):
    data, subset = batch
    event = {}
    value_book(data, subset, event, snapshot=FULL)
    return event


def contributions(db, links, audit, save):
    audit.update(
        inventory_counts=Counter(),
        excluded_contracts=[],
        collateral={},
        financial_batches=0,
        excluded_marks=0,
    )

    def emit(event):
        audit["financial_batches"] += 1
        audit["inventory_counts"].update(event["inventory_counts"])
        audit["excluded_contracts"].extend(event["excluded_contracts"])
        audit["collateral"].update(event["collateral"])
        audit["rounding"] = event["rounding"]
        for mark in event.get("excluded_marks", []):
            save("excluded_mark", mark)
            audit["excluded_marks"] += 1
        yield from event["contributions"]

    # Spawn clean interpreters. Workers receive only the current batch, no
    # inherited database handles, tokens, release state or shared caches.
    queue = deque()
    with ProcessPoolExecutor(max_workers=4, mp_context=get_context("spawn")) as pool:
        for batch in batches(db, links, audit, save):
            queue.append(pool.submit(evaluate, batch))
            if len(queue) >= 6:
                yield from emit(queue.popleft().result())
        while queue:
            yield from emit(queue.popleft().result())
