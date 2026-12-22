"""Book valuation independent of segment membership or caller visibility."""

from collections import Counter, defaultdict
from datetime import date
from decimal import Decimal

from pyshacl import validate
from rdflib import RDF, Graph, Literal
from rdflib.namespace import SH

from ..semantic import E, node
from .book_source import INVENTORIES, SNAPSHOT, ensure, unique
from .release import REFERENCE
from .source import DAY, HERE

COMPONENTS = ("drawn", "undrawn", "derivatives", "guarantees")


def inventory(data, links, audit, *, snapshot=SNAPSHOT):
    records = {}
    excluded = audit["excluded_contracts"] = []
    for name, (source, table, key, owner, directory) in INVENTORIES.items():
        issued = unique(data[name], "instrument_key")
        ensure(len(issued) == len(data[name]), "Duplicate issued instrument")
        for ident, r in issued.items():
            start = date.fromisoformat(r["start_day"])
            end = date.fromisoformat(r["last_day"])
            early = r["early_end"]
            if early:
                ensure(date.fromisoformat(early) <= end, "Late termination")
                end = date.fromisoformat(early)
            ensure(
                r["source_release"] == snapshot
                and start <= end
                and r["ccy"] in REFERENCE["currency"],
                "Invalid register entry",
            )
            state = (
                "expired"
                if end < date.fromisoformat(DAY)
                else "future"
                if start > date.fromisoformat(DAY)
                else "active"
            )
            ensure(r["status"] in {state, "cancelled"}, "Conflicting lifecycle")
            ensure((directory, r["local_party"]) in links, "Unaccounted local party")
            if r["status"] != "active":
                excluded.append([source, table, ident, r["status"]])
        observed = defaultdict(list)
        for row in data[table]:
            ident = row[key]
            ensure(ident in issued, "Observation outside inventory")
            r = issued[ident]
            ensure(
                r["local_party"] == row[owner]
                and r["ccy"] == row.get("currency", row.get("ccy")),
                "Observation owner or currency conflict",
            )
            if table == "lines":
                ensure(
                    row["maturity"] == r["last_day"]
                    and r["servicing_ref"] == row["servicing_ref"],
                    "Facility mismatch",
                )
            if table == "accounts":
                ensure(
                    row["loan_ref"] == r["servicing_ref"]
                    and row["opened"] == r["start_day"],
                    "Servicing mismatch",
                )
            if table == "sureties":
                ensure(row["expires"] == r["last_day"], "Guarantee mismatch")
            if table == "marks" and row["mark_date"] != DAY:
                audit.setdefault("excluded_marks", []).append([ident, row["mark_date"]])
                continue
            ensure(r["status"] != "cancelled", "Cancelled obligation has observation")
            if r["status"] != "active":
                ensure(
                    table == "sureties"
                    or (table == "accounts" and row["closing_minor"] == 0),
                    "Observation outside contract",
                )
                continue
            observed[ident].append(row)
        selected = records[table] = {}
        for ident, r in issued.items():
            if r["status"] != "active":
                continue
            ensure(len(observed[ident]) <= 1, "Duplicate close observation")
            selected[ident] = (
                r,
                observed[ident][0] if observed[ident] else None,
                links[directory, r["local_party"]]["party"],
            )
    audit["inventory_counts"] = {t: len(v) for t, v in records.items()}
    return records


def value_book(data, links, audit, *, snapshot=SNAPSHOT):
    inventory_by_type = inventory(data, links, audit, snapshot=snapshot)
    g = Graph()

    def source(kind, key, system):
        subject = node(kind, key)
        ref = node("source", system + "/" + key)
        g.add((subject, RDF.type, E.FinancialInstrument))
        g.add((subject, E.hasSourceRecord, ref))
        g.add((ref, RDF.type, E.SourceRecord))
        g.add((ref, E.sourceSystem, Literal(system)))
        g.add((ref, E.sourceId, Literal(key)))
        return subject

    rates = unique(data["fx"], "ccy", "rate_date")
    ensure(
        len(rates) == len(data["fx"])
        and all(
            type(r["usd_per_10000"]) is int and r["usd_per_10000"] > 0
            for r in rates.values()
        ),
        "Invalid or duplicate rate",
    )

    if ("USD", DAY) in rates:
        ensure(rates["USD", DAY]["usd_per_10000"] == 10000, "Invalid USD parity")

    def observation(subject, key, ccy, minor):
        g.add((subject, RDF.type, E.Observation))
        for predicate, value in [
            (E.sourceId, key),
            (E.currency, ccy),
            (E.minorUnits, minor),
            (E.fxRate, rates[ccy, DAY]["usd_per_10000"]),
        ]:
            g.add((subject, predicate, Literal(value)))

    def usd(amount, ccy):
        ensure(type(amount) is int and amount >= 0, "Invalid monetary observation")
        rate = rates.get((ccy, DAY))
        if not rate:
            return None
        return (amount * rate["usd_per_10000"] + 500000) // 1000000

    contributions = audit["contributions"] = []

    def add(table, ident, r, party, parts, details):
        rate = rates.get((r["ccy"], DAY))
        contributions.append(
            {
                "table": table,
                "source": {
                    "lines": "lending",
                    "marks": "trading",
                    "sureties": "lending",
                }[table],
                "instrument": ident,
                "party": party,
                "local_party": r["local_party"],
                "as_of": DAY,
                "ccy": r["ccy"],
                "rate": rate,
                "components": parts,
                "observations": details,
                "issue": ("missing_fx" if not rate else "missing_observation")
                if parts is None
                else None,
            }
        )

    collateral = unique(data["pledges"], "pledge_id")
    used = {}
    facilities = inventory_by_type["lines"]
    refs = unique([r for r, _, _ in facilities.values()], "servicing_ref")
    ensure(len(refs) == len(facilities), "Conflicting servicing keys")
    accounts = defaultdict(list)
    for ident, (r, row, party) in sorted(inventory_by_type["accounts"].items()):
        ref = r["servicing_ref"]
        ensure(
            ref in refs and refs[ref]["ccy"] == r["ccy"],
            "Unlinked account or currency conflict",
        )
        accounts[ref].append((ident, row, party))
    for ident, (r, row, party) in facilities.items():
        legs = accounts[r["servicing_ref"]]
        ccy = r["ccy"]
        total = 0
        evidence = []
        unresolved = not party
        complete = bool(legs and row)
        known = {p for _, _, p in legs if p}
        if party:
            known.add(party)
        ensure(len(known) <= 1, "Conflicting account owner")
        for account, leg, client in legs:
            unresolved |= not client
            if not leg:
                complete = False
                continue
            before = usd(total, ccy)
            usd(leg["closing_minor"], ccy)
            total += leg["closing_minor"]
            balance = usd(total, ccy)
            evidence.append(
                {
                    "account": account,
                    "minor": leg["closing_minor"],
                    "usd": None if balance is None else balance - before,
                }
            )
        if row:
            pledge = row["pledge_id"]
            ensure(pledge in collateral, "Missing pledged asset")
            asset = collateral[pledge]
            ensure(asset["valued_on"] <= DAY, "Future asset")
            used[pledge] = usd(asset["appraised_minor"], asset["ccy"])
            ensure(total <= row["committed_minor"], "Overdrawn account")
        parts = None
        if complete and (committed := usd(row["committed_minor"], ccy)) is not None:
            drawn = usd(total, ccy)
            ensure(
                drawn == sum(x["usd"] for x in evidence), "Unreconciled servicing legs"
            )
            parts = {"drawn": drawn, "undrawn": committed - drawn}
            f = source("line", ident, "lending")
            observation(f, ident, ccy, row["committed_minor"])
            g.add((f, RDF.type, E.CreditFacility))
            g.add((f, E.drawnUSD, Literal(drawn)))
            g.add((f, E.commitmentUSD, Literal(committed)))
            asset_node = source("asset", pledge, "lending")
            g.add((f, E.securedBy, asset_node))
            g.add((asset_node, RDF.type, E.Collateral))
            if used[pledge] is not None:
                observation(asset_node, pledge, asset["ccy"], asset["appraised_minor"])
                g.add((asset_node, E.amountUSD, Literal(used[pledge])))
            else:
                g.add((asset_node, E.missingRate, Literal(asset["ccy"])))
            for a in evidence:
                leg_node = source("account", a["account"], "core")
                observation(leg_node, a["account"], ccy, a["minor"])
                g.add((leg_node, RDF.type, E.AccountLeg))
                g.add((leg_node, E.facility, f))
        add(
            "lines",
            ident,
            r,
            None if unresolved else party,
            parts,
            {"facility": row, "accounts": evidence},
        )
    for table, field, component, kind, system in [
        ("marks", "exposure_minor", "derivatives", E.DerivativePosition, "trading"),
        ("sureties", "face_minor", "guarantees", E.Guarantee, "lending"),
    ]:
        for ident, (r, row, party) in inventory_by_type[table].items():
            amount = usd(row[field], r["ccy"]) if row else None
            if amount is not None:
                obj = source(table, ident, system)
                observation(obj, ident, r["ccy"], row[field])
                g.add((obj, RDF.type, kind))
                g.add((obj, E.amountUSD, Literal(amount)))
            add(
                table,
                ident,
                r,
                party,
                None if amount is None else {component: amount},
                row,
            )
    shapes = Graph().parse(HERE / "financial.ttl", format="ttl")
    shapes.remove((E.AmountShape, SH.targetClass, E.Collateral))
    shapes.parse(HERE / "book_collateral.ttl", format="ttl")
    ensure(validate(g, shacl_graph=shapes)[0], "Portfolio financial SHACL")
    audit["collateral"] = used
    audit["rounding"] = (
        "Whole USD from minor units at close, half up. Account allocations are differences of rounded cumulative balances."
    )
    return contributions


def result(contributions, owners, decisions, audit, *, snapshot=SNAPSHOT, record=None):
    components = dict.fromkeys(COMPONENTS, 0)
    amounts = dict.fromkeys(("eligible", "ineligible", "unknown"), 0)
    missing = Counter()
    totals = Counter()
    unattributed = 0
    for entry in contributions:
        root = owners.get(entry["party"])
        bucket = decisions.get(root, "unknown")
        entry.update(root=root, classification=bucket)
        unattributed += root is None
        if record:
            record(entry)
        parts = entry["components"]
        if parts is None:
            missing[bucket] += 1
            continue
        for field, n in parts.items():
            components[field] += n
            amounts[bucket] += n
            totals[root] += n
    ensure(
        sum(amounts.values()) == sum(components.values()) == sum(totals.values()),
        "Unbalanced book",
    )
    book = None if missing else sum(amounts.values())
    eligible = (
        None
        if amounts["unknown"] or missing["eligible"] or missing["unknown"]
        else amounts["eligible"]
    )
    percent = (
        None
        if not book or eligible is None
        else float(round(Decimal(eligible) * 100 / book, 6))
    )
    audit["root_totals"] = [{"root": k, "known_usd": v} for k, v in totals.items()]
    return {
        "as_of": DAY,
        "measure": "gross_commitment_exposure",
        "snapshot": snapshot,
        "segment": "European manufacturing parents below investment grade, worldwide controlled exposure",
        "status": "complete"
        if percent is not None
        else "incomplete"
        if missing or eligible is None
        else "zero_book",
        "eligible_usd": eligible,
        "book_usd": book,
        "share_pct": percent,
        "known_usd": amounts,
        "known_components_usd": components,
        "root_counts": {k: sum(v == k for v in decisions.values()) for k in amounts},
        "quarantined_parties": len(audit["quarantined"]),
        "unattributed_instruments": unattributed,
        "missing_amounts": dict(missing),
        "instrument_counts": audit["inventory_counts"],
        "excluded_contracts": dict(Counter(x[-1] for x in audit["excluded_contracts"])),
        "distinct_pledges": len(audit["collateral"]),
        "unvalued_pledges": sum(v is None for v in audit["collateral"].values()),
    }
