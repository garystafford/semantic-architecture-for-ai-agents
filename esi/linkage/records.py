"""Dated evidence for the continuation. Synthetic inputs are isolated from resolution."""

import json
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from random import Random

from ..enterprise.report import DAY
from ..enterprise.resolve import clean
from ..enterprise.schema import PARTIES
from ..enterprise.synthetic import group


def train_sources():
    """Measure field agreement when populated on independent training cases."""
    counts = defaultdict(Counter)
    for n in range(2, 4002):
        data, links, _ = group(n, 141421)
        people = {p["_id"]: p for p in data["parties"]}
        expected = {(t, i): k for t, i, k, _ in links}
        for t, fields in PARTIES.items():
            for row in data[t]:
                k = expected[t, row[fields[0]]]
                for name, field, master in [
                    ("registration", fields[3], "registration"),
                    ("tax", fields[4], "tax_id"),
                ]:
                    v = clean(row[field])
                    if v:
                        ok = bool(
                            k
                            and v == clean(people[k][master])
                            and row[fields[2]] == people[k]["jurisdiction"]
                        )
                        counts[t, name][ok] += 1
    return {
        t: {
            f: {
                "correct": c[True],
                "incorrect": c[False],
                "odds": (c[True] + 1) / (c[False] + 1),
            }
            for (source, f), c in counts.items()
            if source == t
        }
        for t in PARTIES
    }


def verified(path):
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        out = {}
        for t, i, k, m, start, end in db.execute("select * from verified"):
            if not start <= DAY <= end or m in out.get((t, i), {}):
                raise ValueError("Invalid verified evidence")
            out.setdefault((t, i), {})[m] = k
        return out


def identity(p):
    return p["jurisdiction"], p["registration"], p["tax_id"]


def expanded(path, seed, numbers, keys):
    """Replay public filings and local archives. Persist only the requested local histories."""
    counts = Counter()
    with path.open("x") as out:
        for n in numbers:
            events = []
            data, _, _ = group(
                n, seed, observe=lambda *event, sink=events: sink.append(event)
            )
            firms = data["parties"]
            index = {identity(p): p for p in firms}
            for p in firms:
                triple = identity(p)
                rng = Random(f"filings/{seed}/{triple}")
                if rng.random() < 0.95:
                    end = "2025-05-31" if rng.random() < 0.03 else "2026-12-31"
                    print(
                        json.dumps(
                            [
                                "filing",
                                *triple,
                                p["legal_name"],
                                p["incorporated"],
                                p["address"]["city"],
                                "2025-01-01",
                                end,
                            ]
                        ),
                        file=out,
                    )
                    counts["filings"] += 1
            for t, i, c, r, tax in events:
                if (t, i) not in keys:
                    continue
                rng = Random(f"archive/{seed}/{t}/{i}")
                if rng.random() >= 0.60:
                    continue
                p = index[c, r, tax]
                if len(firms) > 1 and rng.random() < 0.02:
                    p = rng.choice([q for q in firms if q is not p])
                    counts["misfiled"] += 1
                country, reg, tid = identity(p)
                event = rng.choices(
                    ["renewal", "rename", "renumber", "successor", "reassigned"],
                    [59, 26, 10, 3, 2],
                )[0]
                former = (
                    rng.choice(p["aliases"])
                    if event == "rename" and p["aliases"]
                    else p["legal_name"]
                )
                previous = "LEG-" + reg if event == "renumber" else reg
                end = "2025-02-01" if rng.random() < 0.04 else "2026-12-31"
                revoked = "2025-07-01" if rng.random() < 0.03 else ""
                print(
                    json.dumps(
                        [
                            "archive",
                            t,
                            i,
                            country,
                            previous,
                            tid,
                            former,
                            "2020-01-01",
                            "2023-07-01",
                            reg,
                            p["legal_name"],
                            event,
                            end,
                            revoked,
                        ]
                    ),
                    file=out,
                )
                counts["archives"] += 1
    return dict(counts)
