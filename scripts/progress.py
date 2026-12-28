"""Independent source progress checks for a running local simulation session."""

import fcntl
import gzip
import itertools
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path

from harbor.change_worker import replace
from harbor.contract import MONTHS, SOURCE, canonical, require
from harbor.credit_catalog import SOURCE as EXTRA
from harbor.native import Reader, root
from harbor.operational import SYSTEMS, journal, stamp


def profile():
    require(os.getenv("HARBOR_OPERATIONAL") == "1", "operational profile required")
    return json.loads(
        (root() / "bundles" / os.environ["APP_BUNDLE"] / "manifest.json").read_text()
    )["releases"]


@contextmanager
def lock():
    with (root() / "operator" / "lock").open("a") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        yield


def bootstrap():
    for name in profile():
        for part, tables in Reader(name).manifest["parts"].items():
            folder = root() / "register" / name / part
            folder.mkdir(exist_ok=True, parents=True)
            with gzip.open(
                root() / "private" / name / (part + ".instructions.gz"), "rt"
            ) as f:
                for t, rows in itertools.groupby(
                    map(json.loads, f), key=lambda pair: pair[0]
                ):
                    path = folder / (t + ".gz")
                    if not path.exists():
                        with gzip.open(
                            path.with_suffix(".next"), "wt", compresslevel=1
                        ) as dest:
                            for _, row in rows:
                                print(canonical(row), file=dest)
                        path.with_suffix(".next").replace(path)
            for table, count in tables.items():
                if not count and not (folder / (table + ".gz")).exists():
                    with gzip.open(folder / (table + ".gz"), "wt"):
                        pass
    clock = root() / "heartbeat/clock"
    if not clock.exists():
        clock.write_text(stamp(os.environ["HARBOR_START"]))


def completeness(name, src, db, notices):
    # The issued source calendar and the owner's delivery receipts constrain
    # business time. The liveness loop cannot turn missing input into a close.
    from harbor.operational import projected

    folder = root() / "receipts" / name / src
    if (folder / "pending").exists() or (folder / str(len(notices) + 1)).exists():
        return ""
    for i, notice in enumerate(notices, 1):
        path = folder / str(i)
        if not path.is_file() or projected(json.loads(path.read_text())) != notice:
            return ""
    limit = stamp(
        db.manifest.get("watermarks", {}).get(src, MONTHS[-1] + "T23:59:59.999999Z")
    )
    owner = folder / "complete-through"
    if owner.is_file():
        limit = min(limit, stamp(owner.read_text().strip()))
    return min(limit, stamp((root() / "heartbeat/clock").read_text().strip()))


def pulse(name, src):
    with Reader(name).open({src}, "notice") as db:
        notices = journal(db, src, True)
        pos = len(notices)
        through = completeness(name, src, db, notices)
        ready = bool(through)
        tables = SOURCE | EXTRA
        ready = ready and all(
            (root() / "register" / name / part / (table + ".gz")).is_file()
            for part, inventory in db.manifest["parts"].items()
            for table in inventory
            if tables[table] == src
        )
        signal = {
            "pos": pos,
            "ts": time.time(),
            "through": through,
            "ready": ready,
            "generation": db.manifest["generation"],
        }
        with (root() / "operator" / (name + "-" + src + ".lock")).open("a") as file:
            fcntl.flock(file, fcntl.LOCK_EX)
            replace(root() / "heartbeat" / (name + "-" + src), signal)


def signal_source(source):
    for name in profile():
        try:
            pulse(name, source)
        except (
            Exception
        ) as exc:  # noqa: BLE001 - an unavailable source must miss its own heartbeat
            print("stalled", name, source, type(exc).__name__, flush=True)


def tick():
    with ThreadPoolExecutor(max_workers=5) as pool:
        list(pool.map(signal_source, SYSTEMS))


if __name__ == "__main__":
    os.umask(0o077)
    if sys.argv[1:] == ["health"]:
        # A healthy monitor can still report late business data. Only the
        # semantic layer decides whether a particular result is current.
        marker = Path("/tmp/monitor-cycle")
        max_delay = int(os.getenv("HARBOR_MAX_DELAY", "15"))
        fresh = marker.exists() and time.time() - marker.stat().st_mtime < max_delay
        sys.exit(0 if fresh else 1)
    if sys.argv[1:] == ["init"]:
        bootstrap()
    while True:
        tick()
        if sys.argv[1:] != ["session"]:
            break
        if os.getenv("HARBOR_SIMULATOR") == "1":
            Path("/tmp/monitor-cycle").touch()
        time.sleep(5)
