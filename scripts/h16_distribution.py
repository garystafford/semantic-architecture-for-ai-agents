"""Post-publication independent native distribution and sign-control receipt."""

import json
import os
import sys
from collections import Counter, defaultdict

from hc16.contract import canonical, require
from hc16.native import Reader, root
from scripts.h16_proof import exact, inside


def audit(name, run):
    os.umask(0o077)
    dest = root() / "private" / name / run
    dest.mkdir()
    d = "2025-12-31"
    counts = Counter()
    cells = defaultdict(Counter)
    dist = defaultdict(Counter)
    witnesses = {}
    ledger = {}

    def record(key, predicate, k, c, details):
        if predicate:
            counts[key] += 1
            witnesses.setdefault(key, [k, c, details])

    with Reader(name).open() as reader:
        for i in sorted(map(int, reader.manifest["parts"])):
            data = reader.read_part(
                i,
                [
                    "parties",
                    "borrowers",
                    "customers",
                    "counterparties",
                    "subjects",
                    "ratings",
                    "filings",
                    "edges",
                    "lines",
                    "security",
                    "accounts",
                    "postings",
                    "statements",
                    "branches",
                    "fx",
                    "sureties",
                    "trades",
                    "marks",
                ],
            )
            if i == 0:
                rates = {
                    r["currency"]: r["rate"] for r in data["fx"] if r["valued"] == d
                }
            regs = {
                p["registration"]: p["party"] for p in data["parties"] if inside(p, d)
            }
            country = {
                p["party"]: p["jurisdiction"] for p in data["parties"] if inside(p, d)
            }
            incoming = defaultdict(set)
            outgoing = defaultdict(set)
            for r in data["edges"]:
                if r["right"] == "control" and not r["disputed"] and inside(r, d):
                    incoming[r["investee"]].add(r["holder"])
                    outgoing[r["holder"]].add(r["investee"])

            def ancestor(k, incoming=incoming):
                if not incoming[k]:
                    return k, 0
                values = [ancestor(p) for p in incoming[k]]
                require(len({p for p, _ in values}) == 1, "ambiguous control")
                return values[0][0], 1 + max(x for p, x in values)

            parent = {}
            for k in country:
                parent[k], dep = ancestor(k)
                dist["depth"][dep] += 1
                dist["fanout"][len(outgoing[k])] += 1
            mapped = {}
            uncertain = set()
            for t, id_, col in [
                ("borrowers", "borrower_id", "registry_no"),
                ("customers", "cif", "company_no"),
                ("subjects", "subject_id", "registration"),
                ("counterparties", "cp_id", "incorp_ref"),
            ]:
                for row in data[t]:
                    if not inside(row, d):
                        continue
                    mapped[row[id_]] = regs.get(row[col])
                    if not mapped[row[id_]]:
                        dist["unresolved"][t] += 1
                        if t == "subjects":
                            uncertain.update(
                                regs.get(v) for v in row["bounds"].split(",")
                            )
            principal = {
                x["party"]: x["code"]
                for x in data["filings"]
                if x["role"] == "activity"
                and x["designation"] == "primary"
                and inside(x, d)
                and x["approved"]
            }
            grades = {}
            for r in sorted(data["ratings"], key=lambda x: x["effective"]):
                if (
                    r["effective"] <= d
                    and r["recorded"][:10] <= d
                    and r["state"] == "active"
                ):
                    grades[mapped[r["subject_id"]]] = r["grade"]

            def cell(
                p,
                country=country,
                principal=principal,
                grades=grades,
                uncertain=uncertain,
            ):
                return "|".join(
                    [
                        country[p],
                        principal.get(p, "?"),
                        grades.get(p, "?") if p not in uncertain else "?",
                    ]
                )

            for k, p in parent.items():
                cells[cell(p)]["parties"] += 1
                cells[cell(p)]["roots"] += int(k == p)
            accounts = defaultdict(list)
            branches = defaultdict(set)
            for r in data["accounts"]:
                accounts[r["bridge"]].append(r)
            for r in data["branches"]:
                if inside(r, d):
                    branches[r["account"]].add(r["branch"])
            for r in data["statements"]:
                if r["close_day"] == d:
                    dist["native_balance_digits"][
                        len(str(abs(r["balance"]))) if r["balance"] else 0
                    ] += 1
            posts = Counter()
            daily = Counter()
            for e in data["postings"]:
                if e["booked"][:10] <= d:
                    daily[e["account"], e["booked"][:10]] += 1
                if e["booked"][:7] == "2025-12":
                    posts[e["account"]] += e["delta"]
            dist["entries_per_active_day"].update(daily.values())
            active = {r["facility"]: r for r in data["lines"] if inside(r, d)}
            security = defaultdict(set)
            assets = defaultdict(set)
            for r in data["security"]:
                if r["facility"] in active and inside(r, d):
                    security[r["pledge"]].add(r["facility"])
                    assets[r["facility"]].add(r["pledge"])
            positions = defaultdict(list)
            exposure = Counter()

            def add(k, amount, product, parent=parent, exposure=exposure):
                p = parent.get(k)
                if p:
                    cells[cell(p)][product] += 1
                    exposure[p] += amount
                    cells[cell(p)]["gross_usd"] += amount
                else:
                    counts["unassigned_usd"] += amount

            for f, r in active.items():
                k = mapped[r["borrower_id"]]
                c = r["currency"]
                legs = accounts[r["bridge"]]
                dist["branches_per_facility"][
                    len(set().union(*(branches[x["account"]] for x in legs)))
                ] += 1
                if not all(mapped[x["cif"]] == k for x in legs):
                    k = None
                add(k, exact(r["committed"], rates[c]), "facilities")
                if k:
                    movement = sum(posts[x["account"]] for x in legs)
                    shared = any(len(security[v]) > 1 for v in assets[f])
                    positions[k, c].append((f, r["maturity"], shared, movement))
            for r in data["sureties"]:
                if r["expires"] >= d and r["recorded"][:10] <= d:
                    add(
                        mapped[r["obligor"]],
                        exact(r["face"], rates[r["currency"]]),
                        "guarantees",
                    )
            owners = {
                r["trade"]: mapped[r["cp_id"]]
                for r in data["trades"]
                if r["recorded"][:10] <= d
            }
            for r in data["marks"]:
                if r["valued"] == d:
                    add(
                        owners[r["trade"]],
                        exact(r["amount"], rates[r["currency"]]),
                        "trades",
                    )
            for p in set(parent.values()):
                dist["exposure_usd_digits"][
                    len(str(exposure[p])) if exposure[p] else 0
                ] += 1
            ledger.update(exposure)
            for (k, c), v in positions.items():
                if (
                    parent[k] == k
                    or country[parent[k]] != "DE"
                    or sum(x[3] for x in v) >= 0
                ):
                    continue
                due = [x for x in v if d < x[1] <= "2026-03-31"]
                shared = [x for x in due if x[2]]
                other = [
                    s
                    for (who, cc), s in positions.items()
                    if who == k and cc != c and any(d < x[1] <= "2026-03-31" for x in s)
                ]
                record("all_legs_flip", shared and sum(x[3] for x in due) > 0, k, c, v)
                record(
                    "shared_flip",
                    shared
                    and sum(x[3] for x in shared) > 0
                    and sum(x[3] for x in due) < 0,
                    k,
                    c,
                    v,
                )
                record(
                    "different_leg",
                    due and not shared and any(x[1] > "2026-03-31" and x[2] for x in v),
                    k,
                    c,
                    v,
                )
                record(
                    "wrong_currency",
                    not due and other and all(sum(x[3] for x in s) >= 0 for s in other),
                    k,
                    c,
                    [v, other],
                )
                record("day90", any(x[1] == "2026-03-31" for x in v), k, c, v)
                record(
                    "day91", not due and any(x[1] == "2026-04-01" for x in v), k, c, v
                )
            if i % 20 == 0:
                print(i, dict(counts), flush=True)
    summary = {
        "counts": dict(counts),
        "distributions": {k: dict(v) for k, v in dist.items()},
        "cells": {k: dict(v) for k, v in cells.items()},
        "top_ten_usd": sum(sorted(ledger.values(), reverse=True)[:10]),
        "attributed_usd": sum(ledger.values()),
    }
    (dest / "distributions.json").write_text(canonical(summary))
    (dest / "proof.json").write_text(
        canonical({"reads": reader.audit, "witnesses": witnesses})
    )
    base = json.loads((dest.parent / "reconciliation.json").read_text())
    require(
        summary["attributed_usd"] + counts["unassigned_usd"] == base["book_usd"][d],
        "book drift",
    )
    print("independent totals", summary["attributed_usd"], dict(counts))
    require(
        all(
            counts[k] > 0
            for k in [
                "all_legs_flip",
                "shared_flip",
                "different_leg",
                "wrong_currency",
                "day90",
                "day91",
            ]
        ),
        "missing contrast",
    )


if __name__ == "__main__":
    audit(*sys.argv[1:])
