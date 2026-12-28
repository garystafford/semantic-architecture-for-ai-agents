"""New test releases. Always read the original corporate population without modifying it."""

import json
import os
import sys
from collections import defaultdict

from harbor.contract import FIELDS, reference
from harbor.native import partition, root
from scripts.credit_bank import rates
from scripts.load_sources import main as load
from scripts.publish_graph import publish
from scripts.portfolio_controls import BUNDLE, DAY, SEED, book


def slice_records(data, ids):
    # Keep original keys, statements, offsets, shared security and local identifiers.
    result = defaultdict(list)

    def add(t, idx, allowed):
        result[t].extend(r for r in data[t] if r[idx] in allowed)
        return {r[0] for r in result[t]}

    add("parties", 0, ids)
    for t in ("declarations", "roles", "filings", "edges"):
        add(t, 1, ids)
    assert all(r[2] in ids for r in result["edges"])
    regs = {r[4] for r in result["parties"]}
    keys = set()
    for t in ("customers", "borrowers", "counterparties", "subjects"):
        keys.update(add(t, 3, regs))
    for t in (
        "ratings",
        "limits",
        "lines",
        "trades",
        "sureties",
        "accounts",
        "co_borrowers",
    ):
        add(t, 2 if t == "co_borrowers" else 1, keys)
    for t in ("account", "facility", "trade", "guarantee"):
        add(t + "_register", 1, keys)
    for t in (
        "holders",
        "branches",
        "postings",
        "statements",
        "marks",
        "security",
        "weights",
    ):
        base = (
            "lines"
            if t in ("security", "weights")
            else "trades" if t == "marks" else "accounts"
        )
        add(
            t,
            0 if t in ("postings", "statements", "marks") else 1,
            {r[0] for r in result[base]},
        )
    add("pledges", 0, {r[2] for r in result["security"]})
    return result


def join(packets):
    return defaultdict(list, {t: [r for p in packets for r in p[t]] for t in FIELDS})


def cohorts():
    from scripts.credit_portfolio_checks import expected

    bank, values = book()
    groups = {}
    for d in bank:
        links = defaultdict(set)
        for _, a, b, *_ in d["edges"]:
            links[a].add(b)
            links[b].add(a)
        activity = {
            r[1]: r[3]
            for r in d["filings"]
            if r[2] == "activity" and r[4] == "primary" and r[5] <= DAY <= r[6]
        }
        for k, name, _, country, *_ in d["parties"]:
            if k not in values:
                continue
            ids = {k}
            while set.union(ids, *(links[id] for id in ids)) != ids:
                ids = set.union(ids, *(links[id] for id in ids))
            if len(ids) != values[k][0] or ids & values.keys() != {k}:
                continue
            groups[k] = (d, ids, country, activity[k])
    de = [k for k, (_, _, c, a) in groups.items() if c == "DE" and a != "28"][:5]
    eu = [
        k
        for k, (_, _, c, a) in groups.items()
        if c != "DE" and reference(DAY)["region"][c] == "150" and a != "28"
    ][:1]
    small = [
        k
        for k, (_, _, c, a) in groups.items()
        if reference(DAY)["region"][c] != "150" and a == "28"
    ][:4]
    assert list(map(len, (de, eu, small))) == [5, 1, 4]
    keys = de + eu + small
    sample = join([slice_records(*groups[k][:2]) for k in keys])
    assert expected(sample, DAY) == {k: values[k] for k in keys}
    departing = next(k for k in groups if k not in keys and groups[k][0] is bank[1])
    keep = {r[0] for r in bank[1]["parties"]} - groups[departing][1]
    updated = [bank[0], slice_records(bank[1], keep)]
    assert expected(updated[0], DAY) | expected(updated[1], DAY) == {
        k: r for k, r in values.items() if k != departing
    }
    return (
        sample,
        updated,
        {
            "five": sum(values[k][1] for k in de),
            "six": sum(values[k][1] for k in de + eu),
            "departing_group": departing,
            "successor_total_gross_usd": 54938327539 - values[departing][1],
        },
    )


def privacy(base, q, o, bundles):
    x = cohorts()[2]
    for k in q:
        if k.startswith("U2.") or k == "U1.summary":
            q[k]["release"] = "h16psmall"
    for key in ("five", "six"):
        o["U2." + key]["values"]["gross"] = x[key]
    meta = json.loads((base / "bundles/credit2_scopes/manifest.json").read_text())
    for case in ("U1.scoped", "U4.rollover"):
        if q[case]["release"] not in meta.get("credit_releases", []):
            raise ValueError("Republish credit2_scopes from the current portfolio")
    o["U4.rollover"].update(values=x, successor="h16pnew")
    o["U2.rollover"]["successor"] = "h16psmall2"
    bundles.update(full="credit2_scopes", next="credit2_newscope")


def prepare():
    sample, updated, stats = cohorts()
    print(stats, flush=True)
    for n, packets in [
        ("h16psmall", [sample]),
        ("h16psmall2", [sample]),
        ("h16pnew", updated),
    ]:
        if not (partition(n) / "inventory.json").exists():

            def produce(start, count, seed, domain, packets=packets):
                return packets[start // 125].copy()

            load(n, "corporate", 125 * len(packets), SEED, produce, treasury=rates)
    publish("credit2_scopes", ["h16psmall"], root() / "bundles" / BUNDLE)
    publish("credit2_newscope", ["h16psmall2", "h16pnew"])


if __name__ == "__main__":
    os.umask(0o077)
    if sys.argv[1] == "prepare":
        prepare()
    else:
        print(cohorts()[2])
