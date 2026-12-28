"""Exercise the original delivery faults against retained operator instructions."""

import gzip
import json
import re
from pathlib import Path

from harbor.contract import FIELDS
from harbor.native import Reader, root
from harbor.reconcile import compare
from scripts.credit_bank import BANK
from scripts.portfolio_rejections import damage


def delivery_cases():
    cases = re.findall(
        r"^\|[ \t]*((?:P[123]|I[34]|F[1567])\.\w+)[ \t]*\|",
        Path("docs/credit2-controls.md").read_text(),
        re.MULTILINE,
    )
    assert len(cases) == len(set(cases)) == 21, "Expected 21 distinct delivery cases"
    return cases


def test_deliveries():
    cases = delivery_cases()
    with Reader(BANK).open() as db:
        data = db.read_part(0, FIELDS)

    def check(rows, t):
        if rows is None:
            raise ValueError("missing table")
        with gzip.open(root() / "register" / BANK / "0" / (t + ".gz"), "rt") as f:
            compare(map(json.loads, f), ([r[k] for k in FIELDS[t]] for r in rows), t)

    for t, rows in data.items():
        check(rows, t)
    for case in cases:
        changed = damage(case, data)
        try:
            for t, rows in changed.items():
                if data[t] != rows:
                    check(rows, t)
        except ValueError as reason:
            print(case, reason)
        else:
            raise AssertionError(case)
    print(len(cases), "damaged deliveries detected")


if __name__ == "__main__":
    test_deliveries()
