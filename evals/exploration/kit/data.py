"""One immutable projection from the five systems, with an offline reconstruction."""

import json, sys, hashlib
from pathlib import Path
from collections import defaultdict
from evals.three_way.cases import SECTIONS
from evals.three_way.snapshot import encode, digest, load, require
from evals.three_way.__main__ import FROZEN
from esi.enterprise.synthetic import group
from esi.enterprise.store import Snapshot
from esi.enterprise.report import DAY, active
from esi.enterprise.resolve import open_index
from contextlib import closing


def build(db=None):
    original = load(db)
    require(digest(original) == FROZEN, "Original pilot changed")
    rows = defaultdict(list)
    for i in sorted(
        {n for entries in SECTIONS.values() for n, *_ in entries if n is not None}
    ):
        batch, _, _ = group(i, 42)
        for t in ("accounts", "lines", "pledges", "ratings", "marks", "fx"):
            rows[t].extend(batch[t])
    if db:
        for t, key in [("pledges", "pledge_id"), ("ratings", "subject_id")]:
            actual = list(db.read(t, key, [x[key] for x in rows[t]]))
            require(
                sorted(map(encode, rows[t])) == sorted(map(encode, actual)),
                t + " drift",
            )
    # The frozen pilot already verified every other table and resolved mapping.
    with closing(open_index(Snapshot())) as index:
        mapping = {
            i: k
            for k, *_ in original["entities"]
            for (i,) in index.execute(
                "select local_id from decisions where directory='subjects' and kyc=? and status='matched'",
                (k,),
            )
        }
    nodes = {}
    links = []

    def node(i, t, label, **attrs):
        require(i not in nodes, "Duplicate node")
        nodes[i] = dict(type=t, label=label, **attrs)

    def edge(a, p, b, ref):
        links.append([a, p, b, ref])

    for i, name, country, root in original["entities"]:
        node(i, "Entity", name, country=country)
    for a, b, t, start, end, ref in original["edges"]:
        if start <= DAY and (not end or DAY <= end):
            edge(a, "direct" if t == "control" else "minority", b, ref)
    lines = {v["line_id"]: v for v in rows["lines"]}
    refs = {v["servicing_ref"]: i for i, v in lines.items()}
    fx = {v["ccy"]: v["usd_per_10000"] for v in rows["fx"]}
    products = {v["trade_id"]: v for v in rows["marks"] if v["mark_date"] == DAY}
    drawn = {i: amount for _, t, i, amount in original["facts"] if t == "drawn"}
    for k, t, i, value in original["facts"]:
        if t == "drawn":
            continue
        if t == "committed":
            row = lines[i]
            node(
                i,
                "Facility",
                row["product"],
                drawn=drawn[i],
                commitment=value,
                unused=value - drawn[i],
            )
            edge(k, "borrow", i, i)
            edge(i, "security", row["pledge_id"], i)
        if t == "derivatives":
            node(i, "Trade", products[i]["product"], mark=value)
            edge(k, "trade", i, i)
        if t == "guarantees":
            node(i, "Guarantee", "guarantee", face=value)
            edge(k, "owe", i, i)
        if t == "limit":
            node(i, "Limit", "group limit", ceiling=value)
            edge(k, "limit", i, i)
    for a in rows["accounts"]:
        node(a["account"], "Account", a["branch"])
        edge(refs[a["loan_ref"]], "serviced", a["account"], a["account"])
    for p in rows["pledges"]:
        node(
            p["pledge_id"],
            "Asset",
            p["asset_type"],
            appraisal=(p["appraised_minor"] * fx[p["ccy"]] + 500000) // 1000000,
        )
    latest = {}
    for r in sorted(rows["ratings"], key=lambda x: x["effective"]):
        if r["effective"] <= DAY:
            latest[mapping[r["subject_id"]]] = r
    for k, r in latest.items():
        node(r["review_id"], "Rating", r["grade"], outlook=r["outlook"])
        edge(k, "rating", r["review_id"], r["review_id"])
    require(all(a in nodes and b in nodes for a, p, b, ref in links), "Unlinked record")
    return dict(date=DAY, source=FROZEN, nodes=nodes, links=sorted(links))


if __name__ == "__main__":
    if "--db" in sys.argv:
        with Snapshot().open() as db:
            d = build(db)
        require(d == build(), "Reconstruction drift")
    else:
        d = build()
    print(len(d["nodes"]), len(d["links"]), digest(d))
    with Path(sys.argv[1]).open("x") as f:
        f.write(encode(d))
