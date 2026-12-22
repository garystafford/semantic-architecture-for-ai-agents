"""Full release. Only sorted multiset digests and the identity index are persisted as inputs."""

import hashlib
import json

from ..enterprise.store import DATES, FIELDS
from .book_source import EXTENSIONS, TABLES, ensure
from .source import Bank, canonical

FULL = "hc_full1"
READER = FULL + "_"


def fingerprint(hashes):
    h = hashlib.sha256()
    hashes.sort()
    for value in hashes:
        h.update(value)
    return {"count": len(hashes), "sha256": h.hexdigest()}


def hashed(row):
    return hashlib.sha256(canonical(row).encode()).digest()


class FullSource(Bank):
    reader = READER

    def __init__(self, folder):
        super().__init__(folder)
        self.name = FULL
        self.prefix = "e3_" + FULL + "_"
        self.meta = json.loads((self.folder / "manifest.json").read_text())
        ensure(
            self.meta["snapshot"] == FULL and self.meta["groups"] == 25000,
            "Wrong full release",
        )

    def rows(self, t, audit):
        s = TABLES[t]
        name = self.prefix + t
        entry = {"system": s, "table": name}
        audit.setdefault("native", []).append(entry)

        def stream():
            if s == "kyc":
                entry.update(query="find({}).sort({_id:1})", batch_size=4096)
                with self.kyc[name].find({}).sort("_id", 1).batch_size(4096) as cur:
                    yield from cur
                return
            fields = FIELDS[t] if t in FIELDS else EXTENSIONS[t][1]
            query = entry["query"] = f"SELECT {','.join(fields)} FROM {name}"

            def convert(row):
                return {
                    f: str(v) if f in DATES else v
                    for f, v in zip(fields, row, strict=True)
                }

            if s == "trading":
                with self.trades.query_rows_stream(query) as rows:
                    for row in rows:
                        yield convert(row)
            else:
                if s == "lending":
                    from pymysql.cursors import SSCursor

                    cur = self.sql[s].cursor(SSCursor)
                else:
                    cur = self.sql[s].cursor(name="full_scan")
                    cur.itersize = 8192
                with cur:
                    cur.execute(query)
                    for row in cur:
                        yield convert(row)

        hashes = []
        for r in stream():
            hashes.append(hashed(r))
            yield r
        entry["fingerprint"] = fingerprint(hashes)
        ensure(entry["fingerprint"] == self.meta["tables"][t], "Native drift in " + t)
