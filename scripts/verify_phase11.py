"""Independent QA of Phase 1.1. Only this verifier can use the held-out keys."""

import argparse
from collections import Counter, defaultdict
from contextlib import closing
import json
from pathlib import Path
from statistics import median, mean, quantiles

from esi.enterprise.resolve import open_index
from esi.enterprise.store import Snapshot, SOURCE
from scripts.verify_phase1 import require, structure, reconcile, DAY

COMPONENTS = ("drawn", "undrawn", "derivatives", "guarantees")


def distribution(values):
    quartiles = quantiles(values, n=4, method="inclusive")
    return dict(
        n=len(values),
        mean=round(mean(values), 4),
        quartiles=[round(v, 4) for v in quartiles],
    )


def calibration(db, directory):
    fx = {r["ccy"]: r["usd_per_10000"] for r in db.read("fx") if r["rate_date"] == DAY}
    drawn = Counter()
    committed = Counter()
    for r in db.read("accounts"):
        drawn[directory["customers", r["cif"]][0]] += (
            r["closing_minor"] * fx[r["ccy"]] / 1e6
        )
    for r in db.read("lines"):
        committed[directory["borrowers", r["borrower_id"]][0]] += (
            r["committed_minor"] * fx[r["currency"]] / 1e6
        )
    require(committed.keys() == drawn.keys(), "Missing borrower balances")
    sample = [
        p for p in db.read("parties") if p["_id"] in committed and "financials" in p
    ]
    ids = [p["_id"] for p in sample]
    balance = [p["financials"] for p in sample]
    return dict(
        excluded_anchor_borrowers=len(committed) - len(ids),
        assets_millions=distribution([b["assets_usd"] / 1e6 for b in balance]),
        debt_pct=distribution([100 * b["debt_usd"] / b["assets_usd"] for b in balance]),
        commitment_millions=distribution([committed[k] / 1e6 for k in ids]),
        drawn_pct=distribution([100 * drawn[k] / committed[k] for k in ids]),
    )


def history(db, directory, manifest):
    ids = set()
    events = Counter()
    checks = set()
    names = {
        p["_id"]: (
            p["legal_name"],
            p["jurisdiction"],
            p["incorporated"],
            p["registration"],
            p["tax_id"],
        )
        for p in db.read("parties")
        if "financials" in p
    }
    for record in db.kyc[db.prefix + "identity_history"].find():
        key = tuple(record["_id"].split(":"))
        require(
            key in directory and directory[key][0] and key not in ids,
            "Bad source history key",
        )
        name, cc, formed, reg, tax = names[directory[key][0]]
        require(
            (name, cc, formed)
            == (record["legal_name"], record["jurisdiction"], record["incorporated"]),
            "Substituted case identity",
        )
        first = record["events"][0]
        require(
            first["action"] == "onboarding" and first["registration"] == reg,
            "Invalid onboarding evidence",
        )
        last = record["events"][-1]
        if last["action"] == "document_check":
            require(
                (last["registration"], last["tax"]) == (reg, tax),
                "Inconsistent verified identifiers",
            )
        ids.add(key)
        dates = [e["date"] for e in record["events"]]
        require(
            record["incorporated"] <= record["opened"] == dates[0]
            and dates == sorted(dates)
            and dates[-1] <= DAY,
            "Invalid chronology",
        )
        require(
            not ({"kyc", "group", "root", "case_type", "members"} & record.keys()),
            "History leaks labels",
        )
        events.update(e["action"] for e in record["events"])
        if record["events"][-1]["action"] == "document_check":
            checks.add(key)
    require(
        ids == {key for key, (k, _) in directory.items() if k in names},
        "Incomplete KYC history coverage",
    )
    require(len(ids) == manifest["identity_history"], "Wrong number of case files")
    reasons = Counter()
    with closing(open_index(db)) as index:
        require(
            index.execute("SELECT profile,snapshot,revision FROM policy").fetchall()
            == [("phase11-v1", db.name, 3)],
            "Wrong resolution policy",
        )
        bad = index.execute(
            """SELECT COUNT(*) FROM concerns c LEFT JOIN decisions d USING(directory,local_id)
                WHERE d.status IS NULL OR d.status!='review'"""
        ).fetchone()[0]
        require(not bad, "Residual candidate after promotion")
        for t, i, k, reason, candidates in index.execute(
            "SELECT directory,local_id,kyc,reason,candidates FROM decisions WHERE reason LIKE 'verified_history%'"
        ):
            require(
                (t, i) in checks
                and directory[t, i][0] == k
                and json.loads(candidates)[0]["case_file"] == t + ":" + i,
                "Unverified promotion",
            )
            reasons[reason] += 1
    return dict(events=dict(events), verified_links=dict(reasons))


def financial_bands(expected):
    values = [sum(v[0]) / v[2] for v in expected.values()]
    return dict(
        groups=len(values),
        below_90=sum(x < 0.9 for x in values),
        near_90_to_100=sum(0.9 <= x <= 1 for x in values),
        above_100=sum(x > 1 for x in values),
        median_pct=round(100 * median(values), 2),
    )


def sources(db):
    manifest = json.loads((db.folder / "manifest.json").read_text())
    require(
        manifest["profile"] == "phase11-v1" and manifest["snapshot"] == db.name,
        "Wrong profile",
    )
    require(db.counts() == manifest["counts"], "Row count mismatch")
    _, sizes, depths, scopes, dates = structure(db)
    large = {k for k, v in sizes.items() if v >= 50}
    require(
        len(sizes) == 25000
        and len(large) == 125
        and max(sizes.values()) == 250
        and min(depths[k] for k in large) >= 6,
        "Population mismatch",
    )
    expected = {}
    directory = {}
    with (db.folder / "evaluation.jsonl").open() as f:
        for line in f:
            entry = json.loads(line)
            g = entry["group"]
            k = g["root"]
            require(
                k not in expected and sorted(scopes[k]) == g["members"],
                "Wrong perimeter",
            )
            expected[k] = (g["totals"], g["assets"], g["limit"])
            for t, i, entity, kind in entry["links"]:
                require((t, i) not in directory, "Repeated label")
                directory[t, i] = (entity, kind)
    require(scopes.keys() == expected.keys(), "Missing labels")
    reconciled = reconcile(db, directory, scopes, expected)
    days = manifest["valuation_dates"]
    fx = defaultdict(set)
    for r in db.read("fx"):
        fx[r["ccy"]].add(r["rate_date"])
    require(
        len(days) == 13
        and len(fx) == 8
        and all(sorted(s) == days for s in fx.values()),
        "FX gaps",
    )
    require(
        sorted(
            str(r[0])
            for r in db.trades.query(
                f"SELECT DISTINCT mark_date FROM {db.prefix}marks"
            ).result_rows
        )
        == days,
        "Valuation gap",
    )
    bad = db.trades.command(
        f"""SELECT count() FROM (SELECT trade_id FROM {db.prefix}marks GROUP BY trade_id
        HAVING count()!=13 OR uniqExact(mark_date)!=13 OR uniqExact(cp_id)!=1 OR uniqExact(ccy)!=1 OR min(exposure_minor)<0)"""
    )
    require(not bad, "Invalid trade series")
    revisions = defaultdict(list)
    for r in db.read("ceilings"):
        revisions[directory["subjects", r["subject_id"]][0]].append(
            (r["valid_from"], r["valid_until"], r["cap_usd"])
        )
    require(revisions.keys() == expected.keys(), "Missing limits")
    for limits in revisions.values():
        a, b = sorted(limits)
        require(
            a[0] <= a[1] < b[0] <= DAY <= b[1] and min(a[2], b[2]) > 0,
            "Invalid revisions",
        )
    info = dict(
        snapshot=db.name,
        records=manifest["records"],
        reconciled=reconciled,
        credit=financial_bands(expected),
        large_credit=financial_bands({k: expected[k] for k in large}),
        history=history(db, directory, manifest),
        benchmarks=calibration(db, directory),
    )
    return info, large


def check_report(r, g):
    require(r["members"] == g["members"], "Wrong application members")
    if r["status"] == "graph_rejected_missing_limit":
        require(
            all(
                r[field] is None
                for field in ("totals", "subtotal", "assets", "limit", "breach")
            )
            and r["exception_count"] > 0,
            "Graph rejection released financial results",
        )
        return
    if r["status"] == "resolved_scope":
        amounts = r["totals"]
        require(
            [amounts[key] for key in COMPONENTS] == g["totals"]
            and amounts["gross_commitment_exposure"] == sum(g["totals"])
            and r["assets"] == g["assets"]
            and r["limit"] == g["limit"]
            and r["breach"] == max(0, sum(g["totals"]) - g["limit"])
            and r["exception_count"] == 0,
            "Incorrect released report",
        )
    else:
        require(
            r["status"] == "incomplete_review_required"
            and r["totals"] is None
            and r["breach"] is None
            and r["exception_count"] > 0,
            "Improper outcome",
        )
        require(
            all(0 <= r["subtotal"][k] <= v for k, v in zip(COMPONENTS, g["totals"]))
            and r["assets"] <= g["assets"]
            and r["limit"] in (None, g["limit"]),
            "Impossible partial report",
        )


def verify_reports(db, folder, large):
    expected = {}
    with (db.folder / "evaluation.jsonl").open() as f:
        for line in f:
            g = json.loads(line)["group"]
            expected[g["root"]] = g
    with closing(open_index(db)) as idx:
        affected = {k for k, in idx.execute("SELECT DISTINCT kyc FROM concerns")}
        unresolved_limits = {
            i
            for i, in idx.execute(
                "SELECT local_id FROM decisions WHERE directory='subjects' AND status='review'"
            )
        }
    limit_keys = {
        r["subject_id"]
        for r in db.read("ceilings")
        if r["valid_from"] <= DAY <= r["valid_until"]
    }
    missing = limit_keys & unresolved_limits
    with closing(open_index(db)) as idx:
        possible = {
            k
            for k, i in idx.execute(
                "SELECT kyc,local_id FROM concerns WHERE directory='subjects'"
            )
            if i in missing
        }
    counts = Counter()
    released = {}
    large_released = {}
    with (folder / "reports.jsonl").open() as f:
        for line in f:
            row = json.loads(line)
            root = row["root"]
            g = expected.pop(root)
            check_report(row, g)
            reads = {SOURCE[t] for t, n in row["reads"].items() if n}
            require(reads == set(SOURCE.values()), "Missing runtime source")
            has_review = bool(affected.intersection(g["members"]))
            counts["open_review_groups"] += has_review
            if root in large:
                counts["large_open_reviews"] += has_review
            if row["status"] == "graph_rejected_missing_limit":
                require(root in possible, "Unexpected limit rejection")
            if row["status"] == "resolved_scope":
                require(has_review == row["advisory"], "Missing review notification")
                counts["released_with_five_source_evidence"] += (
                    set(row["source_evidence"]) == reads
                )
            counts["validated"] += 1
            counts["all_five_evidence"] += set(row["source_evidence"]) == reads
            counts[row["status"]] += 1
            if row["status"] == "resolved_scope":
                released[root] = (g["totals"], g["assets"], g["limit"])
                if root in large:
                    large_released[root] = released[root]
                counts["released_with_advisories"] += row["advisory"]
    require(not expected and counts["validated"] == 25000, "Incomplete reports")
    return dict(
        counts=counts,
        released=financial_bands(released),
        large_released=financial_bands(large_released),
        incorrect_released=0,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", default="phase11")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--sources-only", action="store_true")
    args = parser.parse_args()
    with Snapshot(args.snapshot).open() as db:
        result, large = sources(db)
        if not args.sources_only:
            v = json.loads((db.folder / "verification.json").read_text())
            require(
                v["snapshot"] == db.name and v["profile"] == "phase11-v1",
                "Mismatched verification",
            )
            result.update(
                identity=v["identity"],
                groups_with_review_candidates=v["groups_with_review_candidates"],
                reports=verify_reports(db, args.out, large),
            )
            rpt = result["reports"]
            require(
                rpt["counts"]["open_review_groups"]
                == v["groups_with_review_candidates"],
                "Review count drift",
            )
            result["targets"] = dict(
                under_10_percent_review=v["groups_with_review_candidates"] < 2500,
                no_false_links=v["identity"]["false_links"] == 0,
                no_incorrect_reports=rpt["incorrect_released"] == 0,
                large_release_at_least_90_percent=rpt["large_released"]["groups"]
                >= 113,
                all_bands=all(
                    rpt["released"][k] > 0
                    for k in ("below_90", "near_90_to_100", "above_100")
                ),
            )
            with (args.out / "summary.json").open("x") as f:
                print(json.dumps(result, indent=2), file=f)
        print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
