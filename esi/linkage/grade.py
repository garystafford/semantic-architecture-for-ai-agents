"""Read withheld labels only after the resolver has produced all decisions."""

import csv
import json
from collections import Counter
from math import expm1, log


def save_decisions(out, variants, roots):
    """Keep exact decision deltas and every group disposition for independent scoring."""
    groups = sorted(set(roots.values()))
    with (out / "changes.jsonl").open("x") as stream:
        for stage, changes, _, queue, blocked, totals, assets, limits in variants:
            for (t, i), (k, why) in sorted(changes.items()):
                print(json.dumps([stage, t, i, k, why]), file=stream)
            with (out / f"ER{stage}.csv").open("x", newline="") as f:
                writer = csv.writer(f)
                writer.writerow(
                    [
                        "root",
                        "open_profiles",
                        "blocked",
                        "drawn",
                        "undrawn",
                        "derivatives",
                        "guarantees",
                        "collateral",
                        "limit",
                        "breach",
                    ]
                )
                for root in groups:
                    if root in blocked:
                        writer.writerow([root, queue.get(root, 0), 1, *([""] * 7)])
                    else:
                        amounts = totals[root]
                        writer.writerow(
                            [
                                root,
                                queue.get(root, 0),
                                0,
                                *amounts,
                                assets.get(root, 0),
                                limits[root],
                                max(0, sum(amounts) - limits[root]),
                            ]
                        )


def read_labels(path, roots, base):
    expected = {}
    links = {}
    with path.open() as f:
        for line in f:
            data = json.loads(line)
            g = data["group"]
            if g["root"] in expected:
                raise ValueError("Duplicate group")
            expected[g["root"]] = g
            for t, i, k, _ in data["links"]:
                if (t, i) in links:
                    raise ValueError("Duplicate profile label")
                links[t, i] = k
    if links.keys() != base.keys():
        raise ValueError("Missing or extra identity labels")
    if {k: g for g, row in expected.items() for k in row["members"]} != roots:
        raise ValueError("Control perimeter mismatch")
    return links, expected


def score(out, base, reviews, labels, expected):
    changes = {i: [] for i in range(6)}
    with (out / "changes.jsonl").open() as f:
        for line in f:
            s, t, i, k, _rule = json.loads(line)
            changes[s].append(((t, i), k))
    links = base.copy()
    reviewed = set(reviews)
    results = []
    linkable = sum(k is not None for k in labels.values())
    previous_queue = previous_blocked = None
    baseline_errors = set()
    failures = []
    for s in range(6):
        for x, k in changes[s]:
            if x not in reviewed or links[x] is not None:
                raise ValueError("Attempt to replace a prior match")
            links[x] = k
            reviewed.remove(x)
        errors = {x for x, k in links.items() if k is not None and k != labels[x]}
        if not s:
            baseline_errors = errors
        for x in errors - baseline_errors:
            failures.append([s, "false_link", x, links[x], labels[x]])
        matched = sum(v is not None for v in links.values())
        queue = set()
        blocked = set()
        seen = set()
        incorrect = 0
        with (out / f"ER{s}.csv").open() as file:
            for r in csv.DictReader(file):
                root = r["root"]
                if root in seen:
                    raise ValueError("Duplicate report")
                seen.add(root)
                if int(r["open_profiles"]):
                    queue.add(root)
                if int(r["blocked"]):
                    blocked.add(root)
                    if any(
                        r[x]
                        for x in (
                            "drawn",
                            "undrawn",
                            "derivatives",
                            "guarantees",
                            "collateral",
                            "limit",
                            "breach",
                        )
                    ):
                        raise ValueError("Definitive output on blocked group")
                    continue
                g = expected[root]
                answer = [
                    int(r[x])
                    for x in (
                        "drawn",
                        "undrawn",
                        "derivatives",
                        "guarantees",
                        "collateral",
                        "limit",
                        "breach",
                    )
                ]
                truth = [
                    *g["totals"],
                    g["assets"],
                    g["limit"],
                    max(0, sum(g["totals"]) - g["limit"]),
                ]
                if answer != truth:
                    incorrect += 1
                    failures.append([s, "wrong_exposure", root, answer, truth])
        if seen != expected.keys():
            raise ValueError("Incomplete group coverage")
        n = len(seen)
        new = len(changes[s])
        results.append(
            {
                "stage": f"ER{s}",
                "profiles": len(base),
                "linkable": linkable,
                "matched": matched,
                "new_links": new,
                "reviews": len(reviewed),
                "unmatched": len(base) - matched - len(reviewed),
                "false_links": len(errors),
                "new_errors": len(errors - baseline_errors),
                "precision": (matched - len(errors)) / matched if matched else None,
                "recall": (matched - len(errors)) / linkable if linkable else None,
                "zero_error_upper_95": (
                    -expm1(log(0.05) / matched) if not errors and matched else None
                ),
                "groups": n,
                "identity_review": len(queue),
                "identity_rate": len(queue) / n,
                "cleared": 0 if s == 0 else len(previous_queue - queue),
                "new_reviews": 0 if s == 0 else len(queue - previous_queue),
                "exposure_blocked": len(blocked),
                "blocked_rate": len(blocked) / n,
                "released": 0 if s == 0 else len(previous_blocked - blocked),
                "new_blocks": 0 if s == 0 else len(blocked - previous_blocked),
                "checked": n - len(blocked),
                "wrong_reports": incorrect,
                "below_target": len(queue) * 10 < n,
                "safe": not (errors - baseline_errors) and incorrect == 0,
            }
        )
        previous_queue, previous_blocked = queue, blocked
    with (out / "failures.jsonl").open("x") as f:
        for row in failures:
            print(json.dumps(row), file=f)
    return results


def floor_counts(roots, reviews):
    counts = Counter()
    for reason, ranked in reviews.values():
        for k in {roots[c["kyc"]] for c in ranked if c["kyc"] in roots}:
            counts[k, reason] += 1
    return dict(Counter(reason for _, reason in counts))
