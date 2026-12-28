"""Bound portfolio ledger joins by packet and account, including split batches."""

import json
import sqlite3
from pathlib import Path
from tempfile import TemporaryDirectory

from .contract import canonical, effective


class AccountEntries:
    def __init__(self, directory: Path, day, cutoff):
        self.day, self.cutoff = day, cutoff
        self.tmp = TemporaryDirectory(dir=directory)
        self.db = sqlite3.connect(Path(self.tmp.name) / "entries.db")
        self.db.execute("pragma cache_size=-4096")
        self.db.execute("create table entries(account text, item text)")
        self.db.execute("create index per_account on entries(account)")

    def extend(self, rows):
        self.db.executemany(
            "insert into entries values(?,?)",
            ((r["account"], canonical(r)) for r in rows),
        )

    def __getitem__(self, account):
        rows = self.db.execute("select item from entries where account=?", (account,))
        return effective(
            (json.loads(item) for (item,) in rows),
            self.day,
            self.cutoff,
            ("account", "seq"),
        )

    def close(self):
        self.db.close()
        self.tmp.cleanup()
