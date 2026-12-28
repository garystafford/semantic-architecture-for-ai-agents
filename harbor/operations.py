"""Read-only reporting on the existing monitor, publication checkpoints and queue."""

import json
import os
import sqlite3
import time
from datetime import datetime, timezone

from .contract import require
from .directory import read_index
from .operational import SYSTEMS, checkpoint, clock, location, projected, stamp


def source_snapshot(name, source, generation, graph, business_time, now):
    """Keep monitor age, business coverage and publication progress independent."""
    row = {
        "source": source,
        "monitor": "unknown",
        "coverage": "unknown",
        "publication": "unknown",
        "observed": None,
        "through": None,
        "published": None,
    }
    try:
        pulse = json.loads((location("heartbeat") / f"{name}-{source}").read_text())
        require(pulse["generation"] == generation, "wrong generation")
        since = now - pulse["ts"]
        row["checked"] = datetime.fromtimestamp(pulse["ts"], timezone.utc).isoformat()
        pos = pulse["pos"]
        require(type(pos) is int and pos >= 0, "bad position")
        row["observed"] = pos
        row["monitor"] = (
            "online"
            if 0 <= since <= int(os.getenv("HARBOR_MAX_DELAY", "15"))
            else "stale"
        )
        if pulse.get("through"):
            row["through"] = stamp(pulse["through"])
        folder = location("receipts") / name / source
        pending = (folder / "pending").exists() or (folder / str(pos + 1)).exists()
        if pending or not pulse.get("ready"):
            row["coverage"] = "pending"
        elif row["monitor"] == "online" and row["through"]:
            row["coverage"] = (
                "current" if row["through"] >= business_time else "delayed"
            )

        head = checkpoint(name, source)
        require(head["generation"] == generation, "wrong checkpoint")
        done = head["pos"]
        require(
            type(done) is int and done >= 0 and len(head["changes"]) == done, "bad head"
        )
        require(
            read_index(name, source, generation, graph, done) == head["changes"],
            "index does not match checkpoint",
        )
        events = []
        # Show only verified, dated metadata. Financial values remain in the source systems.
        for i in range(max(1, pos - 39), pos + 1):
            event = json.loads((folder / str(i)).read_text())
            require(
                event["source"] == source and event["pos"] == i, "mismatched receipt"
            )
            if i <= done:
                require(projected(event) == head["changes"][i - 1], "unmatched notice")
            if stamp(event["recorded"]) <= business_time:
                events.append(
                    {
                        key: event[key]
                        for key in (
                            "source",
                            "change",
                            "event",
                            "target",
                            "recorded",
                            "effective",
                            "replaces",
                            "operation",
                            "pos",
                        )
                    }
                    | {"processed": i <= done}
                )
        row["published"] = done
        if row["monitor"] == "online":
            row["publication"] = (
                "pending"
                if done < pos or pending
                else "synced"
                if done == pos
                else "checking"
            )
        return row, events
    except (KeyError, OSError, TypeError, ValueError, OverflowError, sqlite3.Error):
        # A damaged or unavailable checkpoint must not look like zero outstanding work.
        return row, []


def snapshot(name, generation, graph, jobs):
    at = clock()
    rows, changes = [], []
    for source in SYSTEMS:
        row, events = source_snapshot(name, source, generation, graph, at, time.time())
        rows.append(row)
        changes.extend(events)
    changes.sort(key=lambda e: e["recorded"], reverse=True)
    return {
        "business_time": at,
        "release": name,
        "systems": rows,
        "events": changes[:40],
        "jobs": jobs,
        "observed_at": datetime.now(timezone.utc).isoformat(),
    }


def activity(connection, who, session, role, version, release):
    """Never expose another browser interaction, input filters, or ticket identifiers."""
    rows = connection.execute(
        """SELECT state, channel, done, n, plan FROM jobs
           WHERE owner=? AND session=? AND role=? AND version=? AND expiration>?
           AND state!='expired' ORDER BY rowid DESC""",
        (who, session, role, version, time.time()),
    )
    results = []
    for state, channel, done, total, raw in rows:
        plan = json.loads(raw)
        if plan["release"] == release:
            results.append(
                {
                    "state": state,
                    "channel": channel,
                    "verified": done,
                    "total": total,
                    "report": plan["source"],
                    "as_of": plan["as_of"],
                }
            )
    return results
