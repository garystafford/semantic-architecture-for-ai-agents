"""Read stored snapshot decisions, or create an isolated, fresh replication."""

import json
from collections import defaultdict
from contextlib import closing

from ..enterprise.report import DAY
from ..enterprise.resolve import Resolver, open_index
from ..enterprise.schema import PARTIES
from ..enterprise.synthetic import RATES, group


class Fresh:
    name = "fresh"

    def __init__(self, path, seed=314159, count=2000):
        self.tables = defaultdict(list)
        self.seed = seed
        self.numbers = range(2, count + 2)
        with (path / "evaluation.jsonl").open("x") as out:
            for n in self.numbers:
                data, labels, expected = group(n, seed)
                for table, items in data.items():
                    self.tables[table].extend(items)
                print(json.dumps({"links": labels, "group": expected}), file=out)
        self.tables["fx"] = [
            {"ccy": c, "usd_per_10000": v, "rate_date": DAY} for c, v in RATES.items()
        ]

    def read(self, t):
        return iter(self.tables[t])


def inputs(db, master, fresh_index):
    resolver = Resolver(master.values())
    base = {}
    reviews = {}
    anchors = {}

    def consume(t, i, status, k, reason, ranked):
        x = t, i
        if x in base:
            raise ValueError("Duplicate local party")
        base[x] = k
        if status == "review":
            reviews[x] = (reason, ranked)
        if status == "matched" and reason == "corroborated_identifier":
            anchors[x] = k

    if isinstance(db, Fresh):
        with fresh_index.open("x") as out:
            for t, fields in PARTIES.items():
                for r in db.read(t):
                    x = (t, r[fields[0]], *resolver.match(t, r))
                    consume(*x)
                    print(json.dumps(x), file=out)
    else:
        with closing(open_index(db)) as idx:
            for t, fields in PARTIES.items():
                frozen = {
                    i: (s, k, r, js)
                    for i, s, k, r, js in idx.execute(
                        "select local_id,status,kyc,reason,candidates from decisions where directory=?",
                        (t,),
                    )
                }
                for row in db.read(t):
                    i = row[fields[0]]
                    s, k, r, js = frozen.pop(i)
                    current = resolver.match(t, row)
                    if current != (s, k, r, json.loads(js)):
                        raise ValueError(f"ER0 changed for {i}")
                    consume(t, i, *current)
                if frozen:
                    raise ValueError("Missing source profiles")
            pending = {
                (t, i, k)
                for t, i, k in idx.execute(
                    "select directory,local_id,kyc from concerns"
                )
            }
            if pending != {
                (t, i, c["kyc"]) for (t, i), (_, cs) in reviews.items() for c in cs
            }:
                raise ValueError("Review index mismatch")
    return base, reviews, anchors
