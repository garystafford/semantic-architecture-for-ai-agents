"""Full-population Phase 1 generator. The original bank and its seed are immutable."""

import argparse
import json
from collections import defaultdict
from datetime import date, timedelta
from random import Random

from .schema import AS_OF
from .store import SOURCE, Snapshot
from .synthetic import group, key, postings

PROFILE = "phase1-v1"
# Last weekday in each month, including both original valuation dates.
MONTHS = (
    "2024-12-31",
    "2025-01-31",
    "2025-02-28",
    "2025-03-31",
    "2025-04-30",
    "2025-05-30",
    "2025-06-30",
    "2025-07-31",
    "2025-08-29",
    "2025-09-30",
    "2025-10-31",
    "2025-11-28",
    "2025-12-31",
)


def target_size(number):
    """One group in 200 expands. Smaller international groups are more frequent."""
    if number % 200 == 2:
        return (50, 75, 50, 100, 75, 150, 50, 100, 200, 250)[number // 200 % 10]
    return None


def expand(number, seed, rows, labels, gold):
    size = target_size(number)
    if not size:
        return
    # An independent stream preserves the original company's IDs and obligations.
    branch, profiles, extra = group(
        number, f"{PROFILE}/division/{seed}", division_size=size - len(rows["parties"])
    )
    branch["parties"][0]["is_parent"] = False
    # Only ultimate group roots carry standalone group ceilings.
    del branch["ceilings"]
    rows["ownership"].append(
        {
            "_id": key(Random(f"{PROFILE}/edge/{seed}/{number}"), "E"),
            "holder": gold["root"],
            "investee": extra["root"],
            "right": "control",
            "stake_bp": 10000,
            "valid_from": "",
            "valid_until": "",
        }
    )
    for table, items in branch.items():
        rows[table].extend(items)
    labels.extend(profiles)
    gold["members"] = sorted(gold["members"] + extra["members"])
    gold["totals"] = [
        a + b for a, b in zip(gold["totals"], extra["totals"], strict=True)
    ]
    gold["assets"] += extra["assets"]


def date_rights(rows, rng):
    formed = {p["_id"]: date.fromisoformat(p["incorporated"]) for p in rows["parties"]}
    for edge in rows["ownership"]:
        earliest = max(
            date(2000, 1, 1), formed[edge["holder"]], formed[edge["investee"]]
        )
        # Keep each right's eligibility at the current reporting date unchanged.
        if edge["valid_until"]:
            latest = AS_OF - timedelta(days=1)
            earliest_end = max(date(2021, 1, 1), earliest + timedelta(days=90))
            latest = earliest_end + timedelta(
                days=rng.randint(0, (latest - earliest_end).days)
            )
            edge["valid_until"] = latest.isoformat()
            latest -= timedelta(days=90)
        else:
            latest = AS_OF
        edge["valid_from"] = (
            earliest + timedelta(days=rng.randint(0, (latest - earliest).days))
        ).isoformat()


def share_pledges(rows, labels, members):
    """Spread repeat liens within each perimeter without losing any existing asset."""
    borrowers = {local: k for t, local, k, _ in labels if t == "borrowers" and k}
    pools = defaultdict(list)
    for line in rows["lines"]:
        pools[line["pledge_id"]].append(line)
    # Move a duplicate lien only if its existing borrower retains another lien
    # on that pledge. Minimum of two loans remain on an already shared asset.
    for pool in list(pools.values()):
        for line in pool.copy():
            if len(pool) < 3:
                break
            who = borrowers[line["borrower_id"]]
            if not any(
                x is not line and borrowers[x["borrower_id"]] == who for x in pool
            ):
                continue
            candidates = []
            for pledge, other in pools.items():
                if len(other) >= 4:
                    continue
                owners = {borrowers[x["borrower_id"]] for x in other}
                if who not in owners and all(
                    (k in members) == (who in members) for k in owners
                ):
                    candidates.append((len(other), pledge))
            if candidates:
                _, dest = min(candidates)
                pool.remove(line)
                line["pledge_id"] = dest
                pools[dest].append(line)


def history(rows, rng):
    # Work back from the original November valuation using per-product shocks.
    # Keep the original November and December marks byte-for-byte.
    volatility = {
        "FX forward": 6,
        "interest rate swap": 4,
        "equity option": 15,
        "commodity swap": 10,
    }
    for mark in list(rows["marks"]):
        if mark["mark_date"] != MONTHS[-2]:
            continue
        value = mark["exposure_minor"]
        width = volatility[mark["product"]]
        for day in reversed(MONTHS[:-2]):
            value = (value * (100 + rng.randint(-width, width)) + 50) // 100
            rows["marks"].append({**mark, "mark_date": day, "exposure_minor": value})
    for fx in list(rows["fx"]):
        rate = fx["usd_per_10000"]
        for day in reversed(MONTHS[:-1]):
            if fx["ccy"] != "USD":
                rate = (rate * (1000 + rng.randint(-25, 25)) + 500) // 1000
            rows["fx"].append({**fx, "rate_date": day, "usd_per_10000": rate})


def phase1_group(number, seed=42):
    rows, labels, gold = group(number, seed)
    expand(number, seed, rows, labels, gold)
    # Retain both named example cases and their original ownership dates.
    if number >= 2:
        date_rights(rows, Random(f"{PROFILE}/dates/{seed}/{number}"))
        share_pledges(rows, labels, set(gold["members"]))
    history(rows, Random(f"{PROFILE}/history/{seed}/{number}"))
    return rows, labels, gold


def build(db, seed=42):
    """Use the existing table definitions, real source writers and identity resolver."""
    groups = 25_000
    if db.name in {"bank", "pilot", "holdout"}:
        raise ValueError("Use a fresh snapshot name")
    db.create()
    counts = dict.fromkeys(SOURCE, 0)
    with (db.folder / "evaluation.jsonl").open("x") as truth:
        for start in range(0, groups, 250):
            batch = defaultdict(list)
            for number in range(start, start + 250):
                rows, labels, gold = phase1_group(number, seed)
                print(
                    json.dumps({"links": labels, "group": gold}, separators=(",", ":")),
                    file=truth,
                )
                for t, items in rows.items():
                    batch[t].extend(items)
            for t, items in batch.items():
                Random(f"{seed}/{start}/{t}").shuffle(items)
                db.write(t, items)
                counts[t] += len(items)
            with (
                db.sql["core"].cursor() as cursor,
                cursor.copy(f"COPY {db.prefix}postings FROM STDIN") as writer,
            ):
                for account in batch["accounts"]:
                    for posting in postings(account, seed):
                        writer.write_row(posting)
                    counts["postings"] += account["entry_count"]
            for conn in db.sql.values():
                conn.commit()
            if (start + 250) % 1250 == 0:
                print(f"Loaded {start + 250:,} groups", flush=True)
    if db.counts() != counts:
        raise ValueError("Native source counts differ from generated records")
    db.reconcile_accounts()
    manifest = dict(
        snapshot=db.name,
        profile=PROFILE,
        seed=seed,
        groups=groups,
        counts=counts,
        records=sum(counts.values()),
        valuation_dates=MONTHS,
    )
    with (db.folder / "manifest.json").open("x") as f:
        print(json.dumps(manifest, indent=2), file=f)
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", default="phase1")
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    with Snapshot(args.snapshot).open() as db:
        print(json.dumps(build(db, args.seed), indent=2))


if __name__ == "__main__":
    main()
