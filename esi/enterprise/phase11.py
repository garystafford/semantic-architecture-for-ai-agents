"""Phase 1.1. Generate five native sources. Synthetic keys never enter the resolver."""

import argparse
import json
from collections import defaultdict
from datetime import timedelta
from math import erf, exp, sqrt
from random import Random

from .phase1 import MONTHS, phase1_group
from .schema import AS_OF, PARTIES
from .store import SOURCE, Snapshot
from .synthetic import local, postings

PROFILE = "phase11-v1"
DAY = str(AS_OF)
# Piecewise interpolation through FR Y-14 borrower statistics, Table 1A.
RANK = (0, 0.05, 0.25, 0.50, 0.75, 0.95, 1)
ASSETS = (0.6, 2, 7, 21, 101, 3782, 35000)
CREDIT = (0.35, 1, 2, 4, 16, 184, 1250)
UTILIZATION = (0, 0, 0.02, 0.47, 0.81, 1, 1)
GRADES = ("A", "BBB+", "BBB", "BB", "B", "CCC")
FACTOR = (1.09, 1.05, 1, 0.96, 0.87, 0.73)


def curve(u, points, geometric=False):
    for i, b in enumerate(RANK[1:]):
        if u <= b:
            ratio = (u - RANK[i]) / (b - RANK[i])
            a, z = points[i : i + 2]
            return a * (z / a) ** ratio if geometric else a + (z - a) * ratio
    raise ValueError("Rank outside distribution")


def percentile(z):
    return (1 + erf(z / sqrt(2))) / 2


def grade(z):
    return sum(z > threshold for threshold in (-1.28, -0.85, -0.20, 1.04, 2.06))


def allocate(rows, amount, column):
    # Keep source keys and split the integer residual deterministically.
    for i, r in enumerate(rows):
        r[column] = (amount + i) // len(rows)


def identity_history(rows, labels, rng):
    """Source-specific case files. No canonical entity key or generator condition is stored."""
    master = {p["_id"]: p for p in rows["parties"]}
    profile = {(t, i): (k, c) for t, i, k, c in labels}
    backlog = rng.random() < 0.06
    files = []
    for table, fields in PARTIES.items():
        for r in rows[table]:
            i = r[fields[0]]
            k, issue = profile[table, i]
            if not k:
                continue
            p = master[k]
            if issue == "ambiguous":
                continue
            opened = max(
                p["incorporated"], str(AS_OF - timedelta(days=rng.randint(5600, 6500)))
            )
            updated = str(AS_OF - timedelta(days=rng.randint(1, 160)))
            updated = max(updated, r[fields[-1]])
            record = dict(
                _id=table + ":" + i,
                opened=opened,
                jurisdiction=p["jurisdiction"],
                incorporated=p["incorporated"],
                legal_name=p["legal_name"],
                events=[
                    dict(
                        date=opened, action="onboarding", registration=p["registration"]
                    )
                ],
            )
            lag = {
                "borrowers": 0.36,
                "customers": 0.44,
                "counterparties": 0.61,
                "subjects": 0.53,
            }[table]
            pending = rng.random() < (lag if backlog else lag * 0.001)
            # Unresolved discrepancies remain in the source. Completed corrections
            # retain the old raw values and dated replacement in the case file.
            if issue in {"bad_registration", "conflict", "thin", "stale"}:
                if pending:
                    record["events"].append(dict(date=updated, action="pending"))
                else:
                    fix = issue in {"bad_registration", "conflict"} or (
                        issue == "thin" and rng.random() < 0.83
                    )
                    if fix:
                        record["events"].append(
                            dict(
                                date=updated,
                                action="correction",
                                previous_registration=r[fields[3]],
                                previous_tax=r[fields[4]],
                            )
                        )
                        r[fields[3]], r[fields[4]] = p["registration"], p["tax_id"]
                        r[fields[-1]] = updated
                    record["events"].append(
                        dict(
                            date=updated,
                            action="document_check",
                            registration=p["registration"],
                            tax=p["tax_id"],
                        )
                    )
            else:
                record["events"].append(
                    dict(
                        date=updated,
                        action="periodic_review",
                        registration=p["registration"],
                    )
                )
            files.append(record)
    return files


def controlled(rows, root, day):
    children = defaultdict(list)
    for e in rows["ownership"]:
        if (
            e["right"] == "control"
            and e["valid_from"] <= day
            and (not e["valid_until"] or day <= e["valid_until"])
        ):
            children[e["holder"]].append(e["investee"])
    found = {root}
    todo = [root]
    while todo:
        node = todo.pop()
        for child in children[node]:
            if child in found:
                raise ValueError("Duplicate control")
            found.add(child)
            todo.append(child)
    return found


def finance(rows, labels, gold, rng):
    """Size commitments, limits and contingent exposures from common underwriting inputs."""
    owner = {(t, i): k for t, i, k, _ in labels if k}
    members = set(gold["members"])
    loans = defaultdict(list)
    accounts = defaultdict(list)
    trades = defaultdict(lambda: defaultdict(list))
    guarantees = defaultdict(list)
    ratings = defaultdict(list)
    for line in rows["lines"]:
        loans[owner["borrowers", line["borrower_id"]]].append(line)
    for a in rows["accounts"]:
        accounts[a["loan_ref"]].append(a)
    for m in rows["marks"]:
        trades[owner["counterparties", m["cp_id"]]][m["trade_id"]].append(m)
    for g in rows["sureties"]:
        guarantees[owner["borrowers", g["obligor"]]].append(g)
    for r in rows["ratings"]:
        ratings[owner["subjects", r["subject_id"]]].append(r)

    size = rng.gauss(0, 1)
    quality = rng.gauss(0, 1)
    prospects = {}
    for p in rows["parties"]:
        k = p["_id"]
        rank = percentile(0.65 * size + sqrt(1 - 0.65**2) * rng.gauss(0, 1))
        assets = round(1e6 * curve(rank, ASSETS, True))
        leverage = round(max(0.12, min(0.95, rng.gauss(0.64, 0.20))), 4)
        z = 0.6 * quality + 0.72 * rng.gauss(0, 1) + (leverage - 0.64) * 1.65
        prior = grade(z)
        review = grade(z + rng.gauss(0, 0.42))
        recent = grade(z + rng.gauss(0, 0.54))
        old, current = sorted(ratings[k], key=lambda r: r["effective"])
        old["grade"] = GRADES[prior]
        # The credit review precedes the July decision. A later rating is
        # observable at year end but cannot set a limit retroactively.
        decision = review if current["effective"] < "2025-07-01" else prior
        current["grade"] = GRADES[
            review if current["effective"] < "2025-07-01" else recent
        ]
        p["financials"] = {
            "period_end": "2024-12-31",
            "assets_usd": assets,
            "debt_usd": round(assets * leverage),
        }
        base = 1e6 * curve(rank, CREDIT, True) * exp((0.64 - leverage) * 0.35)
        prospects[k] = (base, decision, prior, GRADES.index(current["grade"]))

    # Size approval envelopes before any draw, guarantee, or valuation is generated.
    prior_capacity = capacity = 0
    initial = controlled(rows, gold["root"], "2022-01-01")
    approval = controlled(rows, gold["root"], "2025-07-01")
    for k in sorted(initial | approval):
        base, d, old, _ = prospects[k]
        weight = bool(loans[k]) + 0.08 * bool(trades[k]) + 0.17 * bool(guarantees[k])
        if k in approval:
            capacity += base * weight * FACTOR[d]
        # The prior period uses the same latent borrower scale with an earlier
        # independent forecast. Neither limit uses observed transaction amounts.
        if k in initial:
            prior_capacity += base * weight * rng.uniform(0.72, 1.14)
    headroom = rng.triangular(1.08, 1.65, 1.3)
    previous, current = sorted(rows["ceilings"], key=lambda r: r["valid_from"])
    previous["cap_usd"] = max(
        10000,
        round(prior_capacity * headroom * rng.uniform(0.78, 1.08) / 10000) * 10000,
    )
    current["cap_usd"] = max(10000, round(capacity * headroom / 10000) * 10000)
    gold["limit"] = current["cap_usd"]
    demand = exp(rng.gauss(0, 0.16))
    market = rng.lognormvariate(0, 0.36)
    pledged = defaultdict(int)
    scoped = set()
    totals = [0] * 4
    for k, (base, d, old, latest) in prospects.items():
        used = [0] * 4
        commitment = round(base * FACTOR[old] * demand * rng.uniform(0.88, 1.12))
        util = curve(percentile(rng.gauss(0, 1) + 0.12 * (latest - d)), UTILIZATION)
        for j, facility in enumerate(loans[k]):
            ccy = facility["currency"]
            amount = (commitment + j) // len(loans[k])
            drawn = round(amount * util)
            facility["committed_minor"] = local(amount, ccy)
            allocate(
                accounts[facility["servicing_ref"]], local(drawn, ccy), "closing_minor"
            )
            pledged[facility["pledge_id"]] += amount
            if k in members:
                scoped.add(facility["pledge_id"])
            used[0] += drawn
            used[1] += amount - drawn
        for g in guarantees[k]:
            amount = round(
                base * 0.17 * demand * rng.uniform(0.65, 1.35) / len(guarantees[k])
            )
            g["face_minor"] = local(amount, g["currency"])
            used[3] += amount
        for marks in trades[k].values():
            value = base * 0.08 / len(trades[k]) * rng.uniform(0.6, 1.35)
            width = {
                "FX forward": 0.06,
                "interest rate swap": 0.04,
                "equity option": 0.15,
                "commodity swap": 0.10,
            }
            for j, m in enumerate(sorted(marks, key=lambda m: m["mark_date"])):
                sigma = width[m["product"]]
                value *= rng.lognormvariate(-(sigma**2) / 2, sigma)
                amount = round(value * market ** (j / 12))
                m["exposure_minor"] = local(amount, m["ccy"])
                if m["mark_date"] == DAY:
                    used[2] += amount
        if k in members:
            totals = [a + b for a, b in zip(totals, used)]
    gold["assets"] = 0
    for p in rows["pledges"]:
        amount = round(pledged[p["pledge_id"]] * rng.uniform(0.35, 1.45))
        p["appraised_minor"] = local(amount, p["ccy"])
        if p["pledge_id"] in scoped:
            gold["assets"] += amount
    gold["totals"] = totals


def calibrated_group(number, seed=42):
    rows, labels, gold = phase1_group(number, seed)
    if number < 2:
        return rows, labels, gold, []
    cases = identity_history(
        rows, labels, Random(f"{PROFILE}/identity/{seed}/{number}")
    )
    finance(rows, labels, gold, Random(f"{PROFILE}/credit/{seed}/{number}"))
    return rows, labels, gold, cases


def ledger(account, seed):
    if account["closing_minor"]:
        yield from postings(account, seed)
        return
    # A fully repaid account closes at zero, even with historical turnover.
    rng = Random(f"repaid/{seed}/{account['account']}")

    prior = 0
    for key, j, day, _ in postings(dict(account, closing_minor=100), seed):
        closing = 0 if j == account["entry_count"] else rng.randint(1, 10000)
        yield key, j, day, closing - prior
        prior = closing


def build(db, seed=42):
    """Use the existing table definitions, real source writers and identity resolver."""
    groups = 25_000
    if db.name in {"bank", "phase1", "pilot", "holdout"}:
        raise ValueError("Use a fresh snapshot name")
    db.create()
    histories = db.kyc.create_collection(db.prefix + "identity_history")
    files = 0
    counts = dict.fromkeys(SOURCE, 0)
    with (db.folder / "evaluation.jsonl").open("x") as truth:
        for start in range(0, groups, 250):
            batch = defaultdict(list)
            history = []
            for number in range(start, start + 250):
                rows, labels, gold, cases = calibrated_group(number, seed)
                history.extend(cases)
                print(
                    json.dumps({"links": labels, "group": gold}, separators=(",", ":")),
                    file=truth,
                )
                for t, items in rows.items():
                    batch[t].extend(items)
            Random(f"cases/{seed}/{start}").shuffle(history)
            histories.insert_many(history)
            files += len(history)
            for t, items in batch.items():
                Random(f"{seed}/{start}/{t}").shuffle(items)
                db.write(t, items)
                counts[t] += len(items)
            with (
                db.sql["core"].cursor() as cursor,
                cursor.copy(f"COPY {db.prefix}postings FROM STDIN") as writer,
            ):
                for account in batch["accounts"]:
                    for posting in ledger(account, seed):
                        writer.write_row(posting)
                    counts["postings"] += account["entry_count"]
            for conn in db.sql.values():
                conn.commit()
            if (start + 250) % 1250 == 0:
                print(f"Loaded {start + 250:,} groups", flush=True)
    if db.counts() != counts or histories.count_documents({}) != files:
        raise ValueError("Native source counts differ from generated records")
    db.reconcile_accounts()
    manifest = dict(
        snapshot=db.name,
        profile=PROFILE,
        seed=seed,
        groups=groups,
        counts=counts,
        identity_history=files,
        records=sum(counts.values()) + files,
        valuation_dates=MONTHS,
    )
    with (db.folder / "manifest.json").open("x") as f:
        print(json.dumps(manifest, indent=2), file=f)
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", default="phase11")
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    with Snapshot(args.snapshot).open() as db:
        print(json.dumps(build(db, args.seed), indent=2))


if __name__ == "__main__":
    main()
