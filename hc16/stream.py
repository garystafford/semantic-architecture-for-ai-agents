"""Constant space per bucket for additive native metrics. Keep every packet digest."""

from .contract import require
from .edition import current


class Stream:
    def __init__(self, plan):
        self.plan = plan
        self.buckets = {}
        self.count = 0
        if not plan.group_by:
            self.bucket({})

    def __len__(self):
        return self.count

    def bucket(self, row):
        key = tuple(row[n] for n in self.plan.group_by)
        if key not in self.buckets:
            require(len(self.buckets) < 100000, "too many distinct buckets for job")
            self.buckets[key] = dict(zip(self.plan.group_by, key)) | {
                "_native": {},
                "_lineage": [],
                "_count": 0,
                "_parts": {},
            }
        return self.buckets[key]

    def append(self, row):
        self.count += 1
        b = self.bucket(row)
        i = row["_ref"][0]
        b["_parts"][i] = b["_parts"].get(i, 0) + 1
        b["_count"] += 1
        if b["_count"] <= 100:
            b["_lineage"].append(row["_ref"])
        for alias, m in self.plan.measures.items():
            op = m[0]
            if op == "count":
                b[alias] = b["_count"]
                continue
            x = row[m[1]]
            unit = row.get("_native", {}).get(m[1])
            if unit:
                require(
                    b["_native"].setdefault(alias, unit) == unit,
                    "mixed currency calculation",
                )
            if alias not in b:
                b[alias] = x
            elif x is None or b[alias] is None:
                b[alias] = None
            elif op == "max":
                b[alias] = max(x, b[alias])
            elif op == "min":
                b[alias] = min(x, b[alias])
            else:
                b[alias] += x

    def result(self):
        for b in self.buckets.values():
            for alias, m in self.plan.measures.items():
                if m[0] == "avg" and b.get(alias) is not None:
                    b[alias] /= b["_count"]
                b.setdefault(
                    alias,
                    current["rules"]["aggregate"]["emptySum"]
                    if m[0] == "sum"
                    else 0
                    if m[0] == "count"
                    else None,
                )
        return list(self.buckets.values())

    @staticmethod
    def eligible(plan):
        return (
            plan.source in ("postings", "marks", "statements")
            and plan.measures
            and all(
                m[0] in ("count", "sum", "avg", "min", "max")
                for m in plan.measures.values()
            )
        )
