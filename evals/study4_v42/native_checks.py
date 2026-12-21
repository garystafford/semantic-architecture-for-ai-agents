"""Offline native integration checks. No model client, answers or scenario scoring."""

from .tools import Session, REFS, record
from .sources import Native
from .contract import OUT, TODAY, PRIOR, filehash, digest, Halt
from .schema import SOURCE
import os, tempfile, time, json
from pathlib import Path
import polars as pl


def exercise(path, metrics):
    with Native() as native:
        with tempfile.TemporaryDirectory() as tmp:
            s = Session(
                "E",
                native,
                Path(tmp) / "checks",
                filehash(OUT / "extension-digests.json"),
            )
            for m, d in metrics:
                start = time.monotonic()
                try:
                    h = s.metric(dict(name=m, date=d))
                    f = s.load(h)
                    if not f.height or f[REFS].list.len().min() < 1:
                        raise Halt("empty measure or missing evidence")
                    order = s.inventory[h]
                    event = dict(
                        metric=m,
                        date=d,
                        rows=f.height,
                        seconds=round(time.monotonic() - start, 2),
                        bytes=order["bytes"],
                        review=f["review"].sum() if "review" in f else None,
                        columns=f.columns,
                        native=[s.inventory[k]["direct"] for k in order["parents"]],
                    )
                    print(event, flush=True)
                    record(path, event)
                except Exception as err:
                    record(path, dict(failure=type(err).__name__, metric=m, date=d))
                    raise
            record(
                path,
                dict(
                    connectors=sorted(native.clients),
                    statements=s.count,
                    total_bytes=s.used,
                ),
            )
            (path.parent / "operations.jsonl").write_bytes(s.journal.read_bytes())


if __name__ == "__main__":
    os.umask(0o077)
    path = OUT / ("native-" + str(time.time_ns()))
    path.mkdir()
    exercise(
        path / "checks.jsonl",
        [
            ("gross", TODAY),
            ("limits", TODAY),
            ("share", TODAY),
            ("gross", PRIOR),
            ("limits", PRIOR),
        ],
    )
