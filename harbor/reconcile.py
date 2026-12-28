"""Compare independently authorized source instructions to actual records by key and value."""

import gzip
import json
import sqlite3
from collections import Counter
from contextlib import closing

from .contract import canonical, require


def compare(expected, actual, table):
    # Counts alone miss substituted IDs, shifted dates, and offsetting edits.
    if hasattr(actual, "__len__") and len(actual) > 20000:
        # Exact multiset comparison on temporary disk. Opposite deltas cannot cancel
        # unless the complete native rows agree, including keys, dates and units.
        with closing(sqlite3.connect("")) as c:
            c.execute("pragma cache_size=-4096")
            c.execute(
                "create table units(row text primary key,balance integer) without rowid"
            )
            for sign, rows in ((1, expected), (-1, actual)):
                c.executemany(
                    "insert into units values (?,?) on conflict(row) do update set balance=balance+excluded.balance",
                    ((canonical(r), sign) for r in rows),
                )
            matched = (
                c.execute("select 1 from units where balance<>0 limit 1").fetchone()
                is None
            )
    else:
        matched = Counter(map(canonical, expected)) == Counter(map(canonical, actual))
    require(matched, "Instruction mismatch: " + table)


def issued_records(reader, part):
    import itertools

    from .native import root

    with gzip.open(
        root() / "private" / reader.name / f"{part}.instructions.gz", "rt"
    ) as src:
        seen = set()
        for t, group in itertools.groupby(map(json.loads, src), lambda pair: pair[0]):
            require(t not in seen, "repeated instruction file section")
            seen.add(t)
            compare((item for _, item in group), reader.rows(t, part), t)
        for t in set(reader.manifest["parts"][str(part)]) - seen:
            compare([], reader.rows(t, part), t)
