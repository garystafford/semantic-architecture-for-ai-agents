"""Business-time and publication fences for operational populations."""

import json
import os
import time
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
from pathlib import Path

from . import telemetry
from .contract import SOURCE, dateplus, require
from .native import Reader, root
from .reconcile import compare

SYSTEMS = ("kyc", "core", "lending", "risk", "trading")
parent_cut = ContextVar("parent_positions", default=None)
selection = ContextVar("operational_snapshot", default=None)


def enabled():
    return os.getenv("HARBOR_OPERATIONAL") == "1"


def supported(day):
    from datetime import date

    from .contract import MONTHS, START

    return day in MONTHS or (
        enabled()
        and START <= day <= MONTHS[-1]
        and date.fromisoformat(day).isoformat() == day
    )


def location(name):
    return Path("/" + name) if os.getenv("HARBOR_DOCKER") == "1" else root() / name


def instant(value):
    if len(value) == 20 and value.endswith("Z"):
        return value[:-1] + ".000000Z"
    return stamp(value)


def stamp(value):
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    require(dt.tzinfo is not None, "time zone required")
    return (
        dt.astimezone(timezone.utc)
        .isoformat(timespec="microseconds")
        .replace("+00:00", "Z")
    )


def journal(db, source, projection=False):
    table = db.prefix + "journal"
    field = "notice" if projection else "payload"
    query = f"SELECT pos,{field} FROM {table} ORDER BY pos"
    if source == "kyc":
        collection = db.kyc[table + ("_notices" if projection else "")]
        rows = (
            (r["pos"], r[field])
            for r in collection.find({}, {"pos": 1, field: 1}).sort("pos")
        )
    elif source == "trading":
        rows = db.trades.query(query).result_rows
    else:
        with db.sql[source].cursor() as c:
            c.execute(query)
            rows = list(c)
    out = []
    seen = set()
    for index, raw in rows:
        row = json.loads(raw)
        require(
            index == len(out) + 1
            and row["pos"] == index
            and row["source"] == source
            and row["event"] not in seen,
            "missing or conflicting " + source + " revision",
        )
        seen.add(row["event"])
        out.append(row)
    return out


def checkpoint(name, source):
    path = location("control") / (name + "-" + source + ".json")
    return json.loads(path.read_text()) if path.exists() else {"pos": 0, "changes": []}


def projected(event):
    allowed = (
        "pos",
        "source",
        "event",
        "recorded",
        "effective",
        "end",
        "change",
        "operation",
        "participants",
        "target",
        "revision",
        "replaces",
    )
    result = {k: event[k] for k in allowed}
    if event["change"] in {
        "transfer",
        "rename",
        "dispute",
        "resolve",
        "identity",
        "register",
    }:
        result["values"] = event["values"]
    if event["change"] == "batch":
        from .credit_catalog import PATHS, links

        rels = []
        for item in event["values"]["records"]:
            if item["table"] in PATHS:
                for a, b, c in links(item["table"], [item["row"]]):
                    rels.append([item["table"], a, b, c])
        if rels:
            result["links"] = rels
    return result


def contexts(name, notice):
    from .graph import edge_context

    for i, (table, a, b, c) in enumerate(notice.get("links", [])):
        context = edge_context(
            name,
            {
                "edge": notice["source"] + "." + str(notice["pos"]) + "." + str(i),
                "recorded": notice["recorded"],
            },
        )
        yield table, context, a, b, c


def read_cut(name, sources, at, day, current, needs_graph):
    with telemetry.span("report.cut"):
        return _read_cut(name, sources, at, day, current, needs_graph)


def _read_cut(name, sources, at, day, current, needs_graph):
    changes = []
    versions = {}
    with Reader(name).open(sources) as db:
        for source in sorted(sources):
            folder = location("receipts") / name / source
            with telemetry.read("journal", source):
                rows = journal(db, source)
            pending = folder / "pending"
            if pending.exists():
                instruction = json.loads(pending.read_text())
                require(
                    instruction["recorded"] > at, "awaiting " + source + " confirmation"
                )
            for row in rows:
                receipt = folder / str(row["pos"])
                require(
                    receipt.is_file() and json.loads(receipt.read_text()) == row,
                    "unauthorized " + source + " revision",
                )
            require(
                not (folder / str(len(rows) + 1)).exists(),
                "missing " + source + " revision",
            )
            if current:
                signal = json.loads(
                    (location("heartbeat") / (name + "-" + source)).read_text()
                )
                require(
                    0
                    <= time.time() - signal["ts"]
                    <= int(os.getenv("HARBOR_MAX_DELAY", "15"))
                    and signal["pos"] == len(rows)
                    and signal.get("ready")
                    and signal.get("generation") == db.manifest["generation"]
                    and signal.get("through", "") >= at,
                    "waiting for " + source + " progress",
                )
            visible = [r for r in rows if r["recorded"] <= at]
            versions[source] = len(visible)
            if needs_graph:
                from .directory import read_index

                required = [
                    r
                    for r in visible
                    if r["change"] not in ("post", "reverse")
                    and (
                        r["change"] != "batch"
                        or projected(r).get("links")
                        or any(
                            x["table"] not in ("marks", "fx")
                            for x in r["values"]["records"]
                        )
                    )
                ]
                needed = max([r["pos"] for r in required], default=0)
                indexed = read_index(
                    name,
                    source,
                    db.manifest["generation"],
                    os.environ["GRAPH_VERSION"],
                    needed,
                )
                require(
                    indexed == [projected(r) for r in visible[:needed]],
                    "unmatched publication",
                )
                state = checkpoint(name, source)
                require(
                    state.get("generation") == db.manifest["generation"],
                    "pending initial publication",
                )
                for row in visible:
                    if row["change"] in (
                        "transfer",
                        "rename",
                        "dispute",
                        "resolve",
                        "identity",
                        "register",
                    ) or projected(row).get("links"):
                        require(
                            row["pos"] <= state["pos"]
                            and state["changes"][row["pos"] - 1] == projected(row),
                            "pending relationship publication",
                        )
            changes.extend(visible)
    if needs_graph:
        # A calculation can gain dependencies through a multi-owner event.
        extra = {
            p[0] for r in changes if r["effective"] <= day for p in r["participants"]
        } - sources
        if extra:
            require(extra <= set(SYSTEMS), "unrecognized participating source")
            return read_cut(name, sources | extra, at, day, current, needs_graph)
        for row in changes:
            if row["operation"] and row["effective"] <= day:
                parts = [
                    r
                    for r in changes
                    if r["operation"] == row["operation"] and r["effective"] <= day
                ]
                require(
                    all(r["participants"] == row["participants"] for r in parts),
                    "conflicting operation register",
                )
                require(
                    sorted(
                        [r["source"], r["target"], r["revision"], r["event"]]
                        for r in parts
                    )
                    == row["participants"],
                    "pending cross-source operation",
                )
    return versions, changes


def clock():
    return stamp((location("heartbeat") / "clock").read_text().strip())


@contextmanager
def pin(plan):
    from .scoped import local_source

    simple = (
        local_source(plan.model_copy(update={"subjects": []}))
        if plan.subjects and plan.source in ("postings", "statements", "accounts")
        else local_source(plan)
    )
    from .credit_catalog import BINDINGS
    from .credit_catalog import SOURCE as EXTRA

    tables = simple or BINDINGS["inputs"].get(plan.source)
    sources = {(SOURCE | EXTRA)[t] for t in tables} if tables else set(SYSTEMS)
    now = clock()
    mode = plan.reporting
    day = plan.as_of
    current = mode == "current"
    if current:
        require(
            day == now[:10] and not plan.cutoff and not plan.known_at,
            "use the active business date",
        )
    at = (
        now
        if current
        else stamp(plan.cutoff or ((plan.known_at or day) + "T23:59:59.999999Z"))
    )
    if not plan.cutoff and not current and (plan.known_at or day) == now[:10]:
        at = now
    require(
        day <= at[:10]
        and at <= now
        and (not plan.membership_at or plan.membership_at <= at[:10]),
        "outside simulation time",
    )
    require(
        not plan.known_at or plan.known_at == at[:10], "conflicting knowledge dates"
    )
    require(
        mode != "restated" or at[:10] > day or bool(plan.cutoff),
        "supply a later cutoff",
    )
    versions, events = read_cut(plan.release, sources, at, day, current, not simple)
    inherited = parent_cut.get() or {}
    require(
        all(inherited[k] == versions[k] for k in inherited.keys() & versions.keys()),
        "source revisions at prior cutoff have changed, refresh required",
    )
    snap = {
        "events": events,
        "positions": versions,
        "day": day,
        "cutoff": at,
        "mode": mode,
        "name": plan.release,
        "scope": (
            plan.subjects
            if simple and plan.source in ("postings", "accounts", "statements")
            else []
        ),
    }
    token = selection.set(snap)
    try:
        yield snap
        if current:
            require(
                now == clock()
                and versions
                == read_cut(plan.release, sources, at, day, True, not simple)[0],
                "changed during calculation",
            )
    finally:
        selection.reset(token)


def revisions(events):
    latest = {}
    for row in events:
        previous = latest.get((row["source"], row["revision"]))
        require(
            (previous["event"] if previous else "") == row["replaces"],
            "broken correction chain",
        )
        latest[(row["source"], row["revision"])] = row
    return list(latest.values())


def overlay(rows, events, field, keys):
    # Correct superseded instructions first. Split rather than discard intervals.
    for e in sorted(revisions(events), key=lambda x: x["pos"]):
        lo, hi = e["effective"], e["end"]
        result = []
        for r in rows:
            start, end = r["valid_from"], r["valid_until"]
            if r[field] != e["target"] or lo > end or hi < start:
                result.append(r)
                continue
            if start < lo:
                result.append(r | {"valid_until": dateplus(lo, -1)})
            result.append(
                r
                | {k: e["values"][k] for k in keys if k in e["values"]}
                | {
                    "valid_from": max(lo, start),
                    "valid_until": min(hi, end),
                    "recorded": e["recorded"],
                }
            )
            if hi < end:
                result.append(r | {"valid_from": dateplus(hi, 1)})
        rows = result
    return rows


def instrument_versions(table, rows, snap):
    from .contract import effective

    keys = {
        "lines": "facility",
        "accounts": "account",
        "trades": "trade",
        "sureties": "guarantee",
    }
    if table not in keys:
        return rows
    # A later delivery can amend a still-active instrument. Select at the
    # business date before joining accounts, allocating or summing exposure.
    return effective(
        (r for r in rows if instant(r["recorded"]) <= snap["cutoff"]),
        snap["day"],
        snap["cutoff"][:10],
        (keys[table],),
    )


def follow_up(plan, prior, summary):
    cutoff = summary["cutoff"]
    require(
        plan.as_of == prior.as_of
        and (not plan.cutoff or stamp(plan.cutoff) == cutoff)
        and (not plan.known_at or plan.known_at == cutoff[:10])
        and plan.membership_at in (None, prior.membership_at),
        "start a fresh report to change the reporting view",
    )
    # A new answer at a previous cutoff is a reconstruction, never another
    # issued document. A previous restatement keeps its correction cutoff.
    return type(plan).model_validate(
        plan.model_dump()
        | {
            "cutoff": cutoff,
            "known_at": cutoff[:10],
            "membership_at": prior.membership_at,
            "reporting": (
                "restated" if prior.reporting == "restated" else "reconstructed"
            ),
        }
    )


def apply_rows(db, source, t, part, fields, records):
    snap = selection.get()
    if not snap:
        return records
    require(
        db.name == snap["name"] and source in snap["positions"], "unbound source read"
    )
    # Source-owned receipts are outside the writable source databases.
    from gzip import open as gzopen

    receipt = location("register") / db.name / str(part) / (t + ".gz")
    require(receipt.is_file(), "missing independent register for " + source + "." + t)
    with gzopen(receipt, "rt") as f:
        expected = map(json.loads, f)
        if source == "core" and snap["scope"]:
            index = fields.index("instrument" if t == "account_register" else "account")
            expected = (row for row in expected if row[index] in snap["scope"])
        compare(expected, records, t)
    events = [
        r for r in snap["events"] if r["source"] == source and r["packet"] == part
    ]
    if not events and t != "postings":
        if "recorded" in fields:
            index = fields.index("recorded")
            return [row for row in records if instant(row[index]) <= snap["cutoff"]]
        return records
    rows = [dict(zip(fields, r, strict=True)) for r in records]
    if t in ("parties", "declarations"):
        for e in revisions([e for e in events if e["change"] == "register"]):
            v = e["values"]
            rows.append(
                (
                    v
                    if t == "parties"
                    else {
                        "event": e["event"],
                        "party": e["target"],
                        "declared": "none",
                        "edges": "",
                    }
                )
                | {
                    "valid_from": e["effective"],
                    "valid_until": e["end"],
                    "recorded": e["recorded"],
                }
            )
    if t == "edges":
        rows = overlay(
            rows,
            [e for e in events if e["change"] in ("transfer", "dispute", "resolve")],
            "edge",
            ["holder", "disputed"],
        )
    if t == "parties":
        rows = overlay(
            rows,
            [e for e in events if e["change"] == "rename"],
            "party",
            ["legal_name"],
        )
    if t in ("postings", "statements"):
        for e in events:
            if e["change"] not in ("post", "reverse"):
                continue
            account = e["target"]
            if snap["scope"] and account not in snap["scope"]:
                continue
            entry = e["values"]
            if t == "postings":
                rows.append(entry)
            else:
                # A pre-generated future statement cannot certify a changed account.
                rows = [
                    r
                    for r in rows
                    if r["account"] != account or r["close_day"] < e["effective"]
                ]
                if e["effective"] <= snap["day"]:
                    control = db.manifest.setdefault("entry_controls", {}).setdefault(
                        snap["day"], {}
                    )
                    control[account] = entry["seq"]
    for e in revisions([e for e in events if e["change"] == "batch"]):
        for change in e["values"]["records"]:
            if change["table"] == t and (
                not snap["scope"]
                or change["row"].get("account", change["row"].get("instrument"))
                in snap["scope"]
            ):
                rows.append(change["row"])
    if t == "postings":
        # The base has already matched all independent instructions and every event has a receipt.
        coverage = db.manifest.setdefault("entry_controls", {}).setdefault(
            snap["day"], {}
        )
        for row in rows:
            if (
                row["booked"][:10] <= snap["day"]
                and instant(row["recorded"]) <= snap["cutoff"]
            ):
                coverage[row["account"]] = max(
                    coverage.get(row["account"], 0), row["seq"]
                )
    return [
        tuple(r[f] for f in fields)
        for r in instrument_versions(t, rows, snap)
        if not r.get("recorded") or instant(r["recorded"]) <= snap["cutoff"]
    ]
