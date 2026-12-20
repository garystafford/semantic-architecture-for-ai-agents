"""Read-only comparison of the native bank and Phase 1, independent of the generator."""

import argparse
from collections import Counter, defaultdict
import json
from statistics import median

from esi.enterprise.report import report
from esi.enterprise.store import Snapshot
from esi.enterprise.schema import AS_OF

DAY = str(AS_OF)


def require(ok, why):
    if not ok:
        raise ValueError(why)


def structure(db):
    parties = {
        p["_id"]: (p["is_parent"], p["incorporated"], p["jurisdiction"])
        for p in db.read("parties")
    }
    children = defaultdict(list)
    dates = Counter()
    for edge in db.read("ownership"):
        parent, child = edge["holder"], edge["investee"]
        start, end = edge["valid_from"], edge["valid_until"]
        require(
            max(parties[parent][1], parties[child][1]) <= start <= DAY,
            "Right predates incorporation",
        )
        require(not end or start <= end, "Invalid ownership interval")
        dates[start] += 1
        children[parent].append(
            (child, edge["right"] == "control" and (not end or DAY <= end))
        )
    visited = set()
    sizes = {}
    scopes = {}
    depths = {}
    for root, (is_parent, _, _) in parties.items():
        if not is_parent:
            continue
        scope = set()
        countries = set()
        todo = [(root, 0, True)]
        size = depth = 0
        while todo:
            k, d, member = todo.pop()
            require(k not in visited, "Duplicate parent or cycle")
            visited.add(k)
            size += 1
            countries.add(parties[k][2])
            if member:
                scope.add(k)
                depth = max(depth, d)
            for child, active in children[k]:
                todo.append((child, d + 1, member and active))
        require(size < 50 or len(countries) > 1, "Large group is domestic")
        sizes[root] = size
        depths[root] = depth
        scopes[root] = scope
    require(visited == parties.keys(), "Unreachable parties")
    return parties, sizes, depths, scopes, dates


def reconcile(db, directory, scopes, expected):
    """Check generated facts using evaluator identities, never the runtime decision index."""
    parent = {k: root for root, members in scopes.items() for k in members}
    fx = {r["ccy"]: r["usd_per_10000"] for r in db.read("fx") if r["rate_date"] == DAY}

    def usd(amount, ccy):
        return (amount * fx[ccy] + 500000) // 1000000

    balances = Counter()
    for r in db.read("accounts"):
        k = directory["customers", r["cif"]][0]
        balances[k, r["loan_ref"], r["ccy"]] += r["closing_minor"]
    pledges = {
        r["pledge_id"]: usd(r["appraised_minor"], r["ccy"]) for r in db.read("pledges")
    }
    totals = defaultdict(lambda: [0, 0, 0, 0])
    security = defaultdict(set)
    for r in db.read("lines"):
        k = directory["borrowers", r["borrower_id"]][0]
        ccy = r["currency"]
        amount = balances.pop((k, r["servicing_ref"], ccy))
        require(0 <= amount <= r["committed_minor"], "Balance outside facility")
        if k in parent:
            root = parent[k]
            drawn = usd(amount, ccy)
            totals[root][0] += drawn
            totals[root][1] += usd(r["committed_minor"], ccy) - drawn
            security[root].add(r["pledge_id"])
    require(not balances, "Unlinked accounts")
    for cp, amount, ccy in db.trades.query(
        f"SELECT cp_id,exposure_minor,ccy FROM {db.prefix}marks WHERE mark_date={{day:Date}}",
        parameters={"day": AS_OF},
    ).result_rows:
        k = directory["counterparties", cp][0]
        if k in parent:
            totals[parent[k]][2] += usd(amount, ccy)
    for r in db.read("sureties"):
        k = directory["borrowers", r["obligor"]][0]
        if k in parent and r["expires"] >= DAY:
            totals[parent[k]][3] += usd(r["face_minor"], r["currency"])
    limits = {}
    for r in db.read("ceilings"):
        if r["valid_from"] <= DAY <= r["valid_until"]:
            k = directory["subjects", r["subject_id"]][0]
            require(k in scopes and k not in limits, "Invalid current limit")
            limits[k] = r["cap_usd"]
    for root, (amounts, assets, limit) in expected.items():
        require(totals[root] == amounts, "Source amounts differ from expected totals")
        require(
            sum(pledges[p] for p in security[root]) == assets, "Collateral mismatch"
        )
        require(limits[root] == limit, "Limit mismatch")
    return len(expected)


def assess(db, extended):
    manifest = json.loads((db.folder / "manifest.json").read_text())
    require(
        manifest["snapshot"] == db.name and manifest["seed"] == 42,
        "Unexpected snapshot or seed",
    )
    if extended:
        require(manifest.get("profile") == "phase1-v1", "Unexpected data profile")
    counts = db.counts()
    require(counts == manifest["counts"], "Native counts changed")
    parties, sizes, depths, scopes, dates = structure(db)
    require(len(sizes) == manifest["groups"] == 25000, "Group count mismatch")
    owners = {}
    directory = {}
    large = []
    expected = {}
    with (db.folder / "evaluation.jsonl").open() as stream:
        for line in stream:
            case = json.loads(line)
            gold = case["group"]
            root = gold["root"]
            require(
                set(gold["members"]) == scopes[root],
                "Control perimeter differs from labels",
            )
            require(root not in expected, "Duplicate root label")
            expected[root] = gold["totals"], gold["assets"], gold["limit"]
            if sizes[root] >= 50:
                large.append(gold)
            for t, local, k, case_type in case["links"]:
                directory[t, local] = (k, case_type)
                if t == "borrowers" and k:
                    owners[local] = k
    require(expected.keys() == sizes.keys(), "Missing root")
    # Use evaluator-only identities to distinguish legal borrowers from duplicate profiles.
    assets = defaultdict(set)
    for line in db.read("lines"):
        assets[line["pledge_id"]].add(owners[line["borrower_id"]])
    require(
        assets.keys() == {p["pledge_id"] for p in db.read("pledges")},
        "Missing or orphan collateral",
    )
    n = db.prefix
    dates_fx = defaultdict(set)
    for r in db.read("fx"):
        require(r["usd_per_10000"] > 0, "Invalid FX rate")
        dates_fx[r["ccy"]].add(r["rate_date"])
    require(len(dates_fx) == 8, "Missing currency")
    marked = {
        str(day)
        for (day,) in db.trades.query(
            f"SELECT DISTINCT mark_date FROM {n}marks"
        ).result_rows
    }
    if extended:
        require(
            sorted(marked) == manifest["valuation_dates"] and len(marked) == 13,
            "Valuation dates differ",
        )
        require(all(days == marked for days in dates_fx.values()), "FX coverage")
    trades, bad = db.trades.query(
        f"""SELECT count(),countIf(n!={len(marked)} OR d!=n OR c!=1 OR p!=1)
        FROM (SELECT trade_id, count() n,uniqExact(mark_date) d, uniqExact(ccy) c, uniqExact(cp_id) p
        FROM {n}marks GROUP BY trade_id)"""
    ).result_rows[0]
    require(not bad, "Inconsistent trade history")
    shared = {k for k, v in assets.items() if len(v) > 1}
    info = dict(
        counts=counts,
        records=sum(counts.values()),
        groups=len(expected),
        groups_reconciled_with_label_identities=reconcile(
            db, directory, scopes, expected
        ),
        valuation_dates=len(marked),
        trades=trades,
        max_companies=max(sizes.values()),
        max_control_depth=max(depths.values()),
        groups_with_six_or_more_control_edges_in_path=sum(
            n >= 6 for n in depths.values()
        ),
        distinct_start_dates=len(dates),
        rights_starting_in_2025=sum(
            n for d, n in dates.items() if d.startswith("2025-")
        ),
        assets_shared_across_companies=len(shared),
        assets_with_three_or_more_companies=sum(len(v) >= 3 for v in assets.values()),
        size_distribution=dict(sorted(Counter(sizes.values()).items())),
    )
    if extended:
        require(
            len(large) == 125 and max(sizes.values()) == 250,
            "Large company groups missing",
        )
        statuses = Counter()
        ratios = []
        for gold in large:
            root = gold["root"]
            require(depths[root] >= 6, "Short hierarchy")
            result = report(db, root)
            require(
                result["member_ids"] == gold["members"], "Report membership mismatch"
            )
            statuses[result["status"]] += 1
            if result["status"] == "resolved_scope":
                require(
                    result["exposure_usd"]["gross_commitment_exposure"]
                    == sum(gold["totals"])
                    and result["unique_collateral_usd"] == gold["assets"]
                    and result["risk_limit_usd"] == gold["limit"],
                    "Incorrect complete exposure",
                )
            else:
                require(
                    result["limit_breach_usd"] is None and "exposure_usd" not in result,
                    "Unsupported decision",
                )
            ratios.append(sum(gold["totals"]) / gold["limit"])
        members = [len(g["members"]) for g in large]
        info["expanded"] = dict(
            total=len(large),
            controlled_including_root=[min(members), max(members)],
            report_status=dict(statuses),
            above_frozen_limit_by_label=sum(v > 1 for v in ratios),
            median_label_usage_to_limit=round(median(ratios), 2),
        )
    return info, parties, directory, shared, scopes


def compare(base, candidate):
    left, old, profiles, shared, scopes = assess(base, False)
    right, new, current, pooled, now = assess(candidate, True)
    require(old.items() <= new.items(), "Existing party lost or changed")
    require(
        profiles.items() <= current.items(),
        "Original directory identity or defect changed",
    )
    require(
        all(now[k] >= members for k, members in scopes.items()),
        "Existing control membership lost",
    )
    require(shared < pooled, "Expected more shared collateral without losing sharing")
    require(
        right["max_control_depth"] > left["max_control_depth"],
        "No deeper control paths",
    )
    require(
        right["distinct_start_dates"] > left["distinct_start_dates"],
        "No new ownership dates",
    )
    missing = candidate.trades.command(f"""SELECT count() FROM
        (SELECT * FROM {base.prefix}marks EXCEPT DISTINCT SELECT * FROM {candidate.prefix}marks
        WHERE mark_date IN ('2025-12-31','2025-11-28'))""")
    require(missing == 0, "Baseline trade marks missing")
    return dict(
        bank=left,
        phase1=right,
        original_parties_retained=len(old),
        original_profiles_retained=len(profiles),
        original_shared_pledges_retained=len(shared),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", default="phase1")
    args = parser.parse_args()
    with Snapshot("bank").open() as bank, Snapshot(args.snapshot).open() as candidate:
        print(json.dumps(compare(bank, candidate), indent=2))
