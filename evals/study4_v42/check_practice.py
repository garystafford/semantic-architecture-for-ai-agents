"""Unpaid exception and contribution checks. No model, no answer grading."""

import json
import os
import tempfile
import time
from pathlib import Path
from .tools import Session
from .sources import Native
from .contract import TODAY, OUT, filehash, Halt, dump
from .exceptions import check_material


def main():
    os.umask(0o077)
    private = json.loads((OUT / "practice-witnesses.json").read_text())
    folder = OUT / ("practice-check-" + str(time.time_ns()))
    folder.mkdir()
    with Native() as db, tempfile.TemporaryDirectory() as tmp:
        s = Session(
            "A", db, Path(tmp) / "guard", filehash(OUT / "extension-digests.json")
        )
        try:
            if private["snapshot"] != s.version:
                raise Halt("wrong version")
            blocked = check_material(s, TODAY)
            gross = set().union(
                *(
                    blocked[t]
                    for t in ("accounts", "lines", "marks", "sureties", "ceilings")
                )
            )
            checks = {
                "scope": private["scope"],
                "clear": private["positive"] not in gross,
                "referral": private["review"] in gross,
                "statements": s.count,
                "exception_counts": {k: len(v) for k, v in blocked.items()},
            }
            (folder / "checks.json").write_text(dump(checks))
            print(checks)
            if not checks["clear"] or not checks["referral"]:
                raise Halt("exception check did not reconcile")
        finally:
            if s.journal.exists():
                (folder / "operations.jsonl").write_bytes(s.journal.read_bytes())


if __name__ == "__main__":
    main()
