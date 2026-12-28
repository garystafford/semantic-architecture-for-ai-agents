"""Append one authorized instruction to its owning source. No runtime write API."""

import json
import os
import re
import sys
from datetime import date
from pathlib import Path

from harbor import credit_catalog as credit
from harbor.contract import FIELDS, KEYS, OPEN, SOURCE, active, canonical, require
from harbor.native import Reader, check_name, root
from harbor.operational import SYSTEMS, clock, journal, projected, stamp

from .progress import lock, profile, tick


def move(value):
    at = stamp(value)
    require(at >= clock(), "clock cannot rewind")
    dest = root() / "heartbeat/clock"
    dest.with_suffix(".next").write_text(at)
    dest.with_suffix(".next").replace(dest)


def commit(db, s, row):
    table = db.prefix + "journal"
    args = (row["pos"], canonical(row), canonical(projected(row)))
    if s == "kyc":
        db.kyc[table].insert_one(
            {"_id": row["event"], "pos": args[0], "payload": args[1], "notice": args[2]}
        )
    elif s == "trading":
        db.trades.insert(table, [args], column_names=["pos", "payload", "notice"])
    else:
        with db.sql[s].cursor() as cur:
            cur.execute(
                f"INSERT INTO {table} (pos,payload,notice) VALUES (%s,%s,%s)", args
            )
        db.sql[s].commit()


def opening_ledger(values, recorded, existing):
    """Only issue initial draws on brand-new servicing accounts, never amend a ledger."""
    issued = [item["row"] for item in values["records"] if item["table"] == "accounts"]
    registers = {
        item["row"]["instrument"]: item["row"]
        for item in values["records"]
        if item["table"] == "account_register"
    }
    draws = values["initial_draws"]
    require(
        issued
        and len(issued) == len(draws)
        and set(draws) == {a["account"] for a in issued} == set(registers)
        and not existing.intersection(draws),
        "new servicing accounts required",
    )
    extra = []
    for a in issued:
        key = a["account"]
        amount = draws[key]
        reg = registers[key]
        require(
            type(amount) is int
            and amount >= 0
            and a["opening"] == 0
            and a["product"] == "servicing"
            and a["opened"] <= recorded[:10] <= a["closed"]
            and (a["cif"], a["currency"], a["bridge"], a["opened"], a["closed"])
            == (reg["local"], reg["currency"], reg["bridge"], reg["start"], reg["end"]),
            "invalid initial advance",
        )
        count = int(amount > 0)
        if amount:
            entry = (
                key,
                1,
                a["opened"] + "T12:00:00Z",
                a["opened"],
                amount,
                a["currency"],
                "draw",
                0,
                "initial draw",
                "",
                recorded,
            )
            extra.append(
                {
                    "table": "postings",
                    "row": dict(zip(FIELDS["postings"], entry, strict=True)),
                }
            )
        close = (key, recorded[:10], amount, count, amount, 0, count, count, recorded)
        extra.append(
            {
                "table": "statements",
                "row": dict(zip(FIELDS["statements"], close, strict=True)),
            }
        )
    return values | {"records": values["records"] + extra}


def make(name, req, history):
    source = req["source"]
    pos = len(history) + 1
    kind = req["change"]
    key = req["target"]
    when = stamp(req["recorded"])
    effective = req["effective"]
    end = req.get("end", OPEN)
    for day in (effective, end):
        require(date.fromisoformat(day).isoformat() == day, "ISO date required")
    require(
        when >= clock()
        and effective <= end
        and (not history or when > history[-1]["recorded"]),
        "monotonic recorded clock",
    )
    revision = req.get("revision", req["event"])
    prior = next((r for r in reversed(history) if r["revision"] == revision), None)
    replaces = req.get("replaces", "")
    require(
        (not prior and not replaces)
        or (
            prior
            and prior["event"] == replaces
            and prior["target"] == key
            and prior["change"] == kind
            and kind not in ("post", "reverse")
        ),
        "stale correction",
    )
    participants = sorted(req.get("participants", []))
    op = req.get("operation", "")
    require(
        (not participants and not op)
        or (
            op
            and [source, key, revision, req["event"]] in participants
            and all(len(part) == 4 and part[0] in SYSTEMS for part in participants)
        ),
        "incomplete coordination",
    )
    require(
        req["actor"].strip()
        and req["reason"].strip()
        and re.fullmatch("[A-Za-z0-9_.-]{1,96}", req["event"]),
        "actor, reason and event ID required",
    )
    packet = req.get("packet", 0)
    v = req["values"]
    with Reader(name).open({source}) as db:

        def base(t):
            return db.read_part(packet, [t])[t]

        def booked(table):
            return [
                item["row"]
                for event in history
                if event["change"] == "batch"
                for item in event["values"]["records"]
                if item["table"] == table
            ]

        if source == "kyc" and kind == "register":
            require(
                set(v)
                == set(FIELDS["parties"]) - {"recorded", "valid_from", "valid_until"}
                and key == v["party"]
                and v["jurisdiction"]
                and v["registration"],
                "complete company registration required",
            )
            parties = base("parties") + [
                x["values"] | {"valid_from": x["effective"], "valid_until": x["end"]}
                for x in history
                if x["change"] == "register"
            ]
            require(
                not any(
                    p["party"] == key
                    or (
                        p["registration"] == v["registration"]
                        and p["jurisdiction"] == v["jurisdiction"]
                        and p["valid_from"] <= end
                        and effective <= p["valid_until"]
                    )
                    for p in parties
                ),
                "duplicate party or overlapping registration",
            )
        elif source == "kyc" and kind == "identity":
            from harbor.contract import DIRS

            require(
                set(v) == {"directory", "party", "candidates"}
                and v["directory"] in DIRS.values(),
                "unknown identity system",
            )
            registered = {
                p["party"] for p in base("parties") if active(p, effective, when[:10])
            }
            registered.update(
                r["target"]
                for r in history
                if r["change"] == "register" and r["effective"] <= effective <= r["end"]
            )
            require(
                (not v["party"] or v["party"] in registered)
                and set(v["candidates"]) <= registered
                and re.fullmatch("[a-zA-Z0-9_-]{1,96}", key),
                "unresolved party or invalid identity key",
            )
        elif source == "kyc" and kind in ("transfer", "dispute", "resolve", "rename"):
            parties = {
                r["party"] for r in base("parties") if active(r, effective, when[:10])
            }
            parties.update(
                r["target"]
                for r in history
                if r["change"] == "register" and r["effective"] <= effective <= r["end"]
            )
            if kind == "rename":
                require(
                    key in parties
                    and set(v) == {"legal_name"}
                    and 1 <= len(v["legal_name"].strip()) <= 96,
                    "invalid new name",
                )
            else:
                (edge,) = [r for r in base("edges") if r["edge"] == key]
                require(
                    set(v) == {"holder"}
                    and v["holder"] in parties
                    and edge["investee"] != v["holder"]
                    and effective >= edge["valid_from"],
                    "invalid control endpoints",
                )
                v = v | {
                    "investee": edge["investee"],
                    "disputed": int(kind == "dispute"),
                }
        elif source == "core" and kind in ("post", "reverse"):
            require(effective == when[:10], "posting day")
            (account,) = [
                r
                for r in base("accounts") + booked("accounts")
                if r["account"] == key and r["opened"] <= effective <= r["closed"]
            ]
            entries = [
                r for r in base("postings") + booked("postings") if r["account"] == key
            ]
            entries.extend(
                r["values"]
                for r in history
                if r["target"] == key and r["change"] in ("post", "reverse")
            )
            require(
                all(r["booked"] <= when for r in entries),
                "earlier posting still pending",
            )
            seq = len(entries) + 1
            if kind == "reverse":
                (original,) = [
                    r
                    for r in history
                    if r["event"] == v["original"]
                    and r["target"] == key
                    and r["change"] == "post"
                ]
                reversal = original["values"]["seq"]
                require(
                    not any(r["reversal"] == reversal for r in entries),
                    "already reversed",
                )
                delta = -original["values"]["delta"]
            else:
                reversal = 0
                delta = v["delta"]
                require(
                    type(delta) == int and delta != 0,
                    "nonzero integer in native minor units required",
                )
            require(
                account["opening"] + sum(r["delta"] for r in entries) + delta >= 0
                or account["product"] != "servicing",
                "principal overpayment",
            )
            v = {
                "account": key,
                "seq": seq,
                "booked": when,
                "value_day": effective,
                "delta": delta,
                "currency": account["currency"],
                "event_type": (
                    "reversal" if reversal else ("draw" if delta > 0 else "repayment")
                ),
                "reversal": reversal,
                "purpose": req["reason"],
                "counterparty": "",
                "recorded": when,
            }
        elif kind == "batch":
            # Exact, independent expected keys. The complete delivery is one native row,
            # including for ClickHouse, so partial batches are never visible.
            fields = FIELDS | credit.FIELDS
            require(not op or v["records"], "empty operation component")
            delivered = []
            for item in v["records"]:
                t, r = item["table"], item["row"]
                require(
                    t in fields
                    and (SOURCE | credit.SOURCE)[t] == source
                    and set(r) == set(fields[t])
                    and r["recorded"] == when,
                    "source or schema mismatch",
                )
                require(
                    t not in ("edges", "postings", "statements", "parties"),
                    "use dedicated command",
                )
                if t == "fx":
                    require(type(r["rate"]) == int and r["rate"] > 0, "invalid price")
                delivered.append(
                    [t] + [r[k] for k in KEYS.get(t, [fields[t][0], "recorded"])]
                )
            from scripts.credit_shapes import validated_links

            for table in {i["table"] for i in v["records"]} & credit.PATHS.keys():
                list(
                    validated_links(
                        table, [i["row"] for i in v["records"] if i["table"] == table]
                    )
                )
            require(
                len(set(map(canonical, delivered))) == len(delivered)
                and sorted(delivered) == sorted(v["expected"]),
                "incomplete batch",
            )
            if "initial_draws" in v:
                require(
                    source == "core" and op and not replaces,
                    "initial draws require a coordinated opening",
                )
                existing = {
                    a["account"]
                    for a in db.read_cover(0, ["accounts"])["accounts"]
                    + booked("accounts")
                }
                v = opening_ledger(v, when, existing)
        else:
            raise ValueError("unsupported source action")
    return {
        "source": source,
        "pos": pos,
        "packet": packet,
        "change": kind,
        "target": key,
        "recorded": when,
        "effective": effective,
        "end": end,
        "event": req["event"],
        "revision": revision,
        "replaces": replaces,
        "operation": op,
        "participants": participants,
        "values": v,
        "instruction": req,
    }


def append(name, req):
    require(
        check_name(name) in profile() and req["source"] in SYSTEMS,
        "unknown population or system",
    )
    s = req["source"]
    folder = root() / "receipts" / name / s
    folder.mkdir(parents=True, exist_ok=True)
    pending = folder / "pending"
    with lock(), Reader(name).open({s}, "owner") as db:
        history = journal(db, s)
        prior = next((r for r in history if r["event"] == req["event"]), None)
        if prior:
            require(prior["instruction"] == req, "conflicting replay")
            item = prior
        else:
            if s == "risk":
                from .risk_proposal import confirm

                confirm(db, req)
            item = make(name, req, history)
        receipt = folder / str(item["pos"])
        if receipt.exists():
            require(json.loads(receipt.read_text()) == item, "conflicting receipt")
        else:
            if pending.exists():
                require(
                    json.loads(pending.read_text()) == item,
                    "recover previous source write first",
                )
            else:
                with pending.open("x") as f:
                    f.write(canonical(item))
                    f.flush()
                    os.fsync(f.fileno())
            if not prior:
                commit(db, s, item)
            require(journal(db, s)[-1] == item, "unconfirmed native write")
            pending.rename(receipt)
        if item["recorded"] > clock():
            move(item["recorded"])
        tick()
        return item["pos"]


if __name__ == "__main__":
    os.umask(0o077)
    if sys.argv[1] == "coverage":
        name, src, through = sys.argv[2:5]
        require(name in profile() and src in SYSTEMS, "unknown source")
        with lock():
            folder = root() / "receipts" / name / src
            folder.mkdir(parents=True, exist_ok=True)
            path = folder / "complete-through"
            path.with_suffix(".next").write_text(stamp(through))
            path.with_suffix(".next").replace(path)
            tick()
    elif sys.argv[1] == "advance":
        profile()
        with lock():
            move(sys.argv[2])
    else:
        instruction = (
            json.load(sys.stdin)
            if sys.argv[2] == "-"
            else json.loads(Path(sys.argv[2]).read_text())
        )
        print("Confirmed position", append(sys.argv[1], instruction))
