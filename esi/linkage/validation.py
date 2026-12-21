"""Reconstruct incremental decisions and compare the persisted group reports to withheld totals."""

import csv
import json
from collections import Counter
from math import expm1, log


def read_changes(folder):
    with (folder / "changes.jsonl").open() as file:
        for s, t, i, k, why in map(json.loads, file):
            yield s, (t, i), k, why


def reports(path, expected, queue, material):
    seen = set()
    blocked = set()
    errors = []
    keys = [
        "drawn",
        "undrawn",
        "derivatives",
        "guarantees",
        "collateral",
        "limit",
        "breach",
    ]
    with path.open() as file:
        for row in csv.DictReader(file):
            root = row["root"]
            if root in seen or int(row["open_profiles"]) != queue[root]:
                raise ValueError("Invalid group coverage or review count")
            seen.add(root)
            g = expected[root]
            if row["blocked"] == "1":
                if any(row[key] for key in keys):
                    raise ValueError("Amounts exposed despite block")
                blocked.add(root)
                continue
            if root in material or row["blocked"] != "0":
                raise ValueError("Released group with material uncertainty")
            truth = [
                *g["totals"],
                g["assets"],
                g["limit"],
                max(0, sum(g["totals"]) - g["limit"]),
            ]
            actual = [int(row[key]) for key in keys]
            if truth != actual:
                errors.append(["wrong_report", root, actual, truth])
    if seen != expected.keys():
        raise ValueError("Missing group results")
    return blocked, errors


def evaluate(folder, prior, er5, base, reviews, roots, truth, groups, material):
    pending = reviews.copy()
    links = base.copy()
    for _, x, k, _ in read_changes(prior):
        del pending[x]
        links[x] = k
    changes = {s: [] for s in (6, 7, 8)}
    for s, x, k, why in read_changes(folder):
        changes[s].append((x, k, why))
    results = []
    failures = []
    n = len(groups)
    m = sum(v is not None for v in truth.values())
    matched5 = sum(v is not None for v in links.values())
    original_errors = {x for x, k in links.items() if k and k != truth[x]}
    for s in range(5, 9):
        new = changes.get(s, [])
        for x, k, why in new:
            if (
                x not in pending
                or links[x] is not None
                or not k
                or k != pending[x][1][0]["kyc"]
                or not why.get("rule")
            ):
                raise ValueError("Invalid incremental assignment")
            links[x] = k
            del pending[x]
        queue = Counter()
        affected = set()
        for x, (_, cs) in pending.items():
            ids = {roots[c["kyc"]] for c in cs if c["kyc"] in roots}
            queue.update(ids)
            if x in material:
                affected.update(ids)
        errors = {x for x, k in links.items() if k is not None and k != truth[x]}
        for x in sorted(errors - original_errors):
            failures.append([s, "false_link", x, links[x], truth[x]])
        matched = sum(k is not None for k in links.values())
        blocked, wrong = reports(
            (prior if s == 5 else folder) / f"ER{s}.csv", groups, queue, affected
        )
        failures.extend([s, *r] for r in wrong)
        current = set(queue)
        if s == 5:
            before = current
            held = blocked
            if (
                matched,
                len(pending),
                len(errors),
                len(current),
                len(blocked),
                len(wrong),
            ) != tuple(
                er5[k]
                for k in [
                    "matched",
                    "reviews",
                    "false_links",
                    "identity_review",
                    "exposure_blocked",
                    "wrong_reports",
                ]
            ):
                raise ValueError("ER5 replay mismatch")
        if current - before or blocked - held:
            raise ValueError("New review or exposure block")
        total_new = matched - matched5
        results.append(
            {
                "stage": f"ER{s}",
                "groups": n,
                "identity_review": len(current),
                "identity_rate": len(current) / n,
                "cleared": len(before - current),
                "reviews": len(pending),
                "exposure_blocked": len(blocked),
                "blocked_rate": len(blocked) / n,
                "released": len(held - blocked),
                "checked": n - len(blocked),
                "wrong_reports": len(wrong),
                "profiles": len(base),
                "linkable": m,
                "matched": matched,
                "unmatched": len(base) - len(pending) - matched,
                "new_links": len(new),
                "added_since_er5": total_new,
                "false_links": len(errors),
                "new_errors": len(errors - original_errors),
                "precision": (matched - len(errors)) / matched if matched else None,
                "recall": (matched - len(errors)) / m if m else None,
                "additional_upper_95": (
                    -expm1(log(0.05) / total_new)
                    if total_new and not errors - original_errors
                    else None
                ),
                "below_target": len(current) * 10 < n,
                "safe": not (errors - original_errors or wrong),
            }
        )
        before, held = current, blocked
    with (folder / "failures.jsonl").open("x") as file:
        for row in failures:
            print(json.dumps(row), file=file)
    return results
