"""Independent disposable policy population. Never installed in analytical containers."""

import sys
from collections import defaultdict

from harbor.contract import DIRS, FIELDS, require
from scripts.generate_sources import build
from scripts.load_sources import main


def singletons(start, count, seed, domain):
    require(start == 0 and count == 23 and domain == "cases", "policy population")
    result = defaultdict(list)
    for n in range(count):
        # Sample a normal, complete, one-party source population with positive credit.
        j = n * 1000
        while True:
            j += 1
            if j % 61 == 0:
                continue
            rows = build(j, 1, seed, "corporate")
            if len(rows["parties"]) == 1 and rows["lines"]:
                break
        cc = "DE" if n < 5 else "IT" if n == 5 else "JP"
        activity = "28" if n < 4 else "46"
        for t, items in rows.items():
            for row in items:
                r = dict(zip(FIELDS[t], row, strict=True))
                if t == "parties":
                    r["jurisdiction"] = cc
                if t in DIRS.values():
                    r[FIELDS[t][2]] = cc
                if t == "filings":
                    if r["role"] == "registration":
                        r["code"] = cc
                    if r["role"] == "activity" and r["designation"] == "primary":
                        r["code"] = activity
                result[t].append(tuple(r.values()))
    return result


if __name__ == "__main__":
    main(sys.argv[1], "cases", 23, int(sys.argv[2]), singletons)
