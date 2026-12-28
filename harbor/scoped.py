"""Plans with sufficient local evidence bypass unrelated services."""

from collections import defaultdict
from types import SimpleNamespace

from .contract import DIRS, FIELDS, KEYS, REGISTERS, START, active, effective, status
from .planner import NESTED


def referenced(x):
    if isinstance(x, dict):
        for v in x.values():
            yield from referenced(v)
    elif isinstance(x, list):
        for v in x:
            yield from referenced(v)
    elif isinstance(x, str) and x.startswith("$"):
        yield x[1:].split(".")[-1]


def local_source(plan):
    t = plan.source
    if t not in (
        "postings",
        "statements",
        "fx",
        "marks",
        "filings",
        "ratings",
        "accounts",
        "lines",
        "sureties",
        "trades",
        "edges",
        "roles",
        "branches",
        "security",
        "pledges",
        "limits",
        *DIRS.values(),
        *REGISTERS,
    ):
        return None
    if plan.subjects and t != "fx":
        # A party or product reference is a semantic selection. Only a direct
        # local key can be satisfied from a single physical source.
        return None
    expr = [plan.where, *plan.select.values()]

    def nested(v):
        return isinstance(v, list) and (
            v[0] in NESTED | {"first"} or any(map(nested, v[1:]))
        )

    if any(map(nested, expr)):
        return None
    if t == "statements" and set(referenced(expr)) <= set(FIELDS[t]) | {"currency"}:
        return [t, "accounts"]
    if (
        t == "accounts"
        and not set(referenced(expr)) - set(FIELDS[t]) - {"balance", "basis"}
        and set(referenced(expr)) & {"balance", "basis"}
    ):
        from .operational import enabled

        if enabled():
            return [
                "accounts",
                "account_register",
                "branches",
                "postings",
                "statements",
            ]
    if set(referenced(expr)) - set(FIELDS[t]) - {"status"}:
        return None
    if t in DIRS.values():
        return [t]
    if t in ("accounts", "lines", "sureties", "trades"):
        return [
            t,
            {
                "accounts": "account",
                "lines": "facility",
                "sureties": "guarantee",
                "trades": "trade",
            }[t]
            + "_register",
        ] + (["branches"] if t == "accounts" else [])
    return [t]


def local_rows(data, plan, packet):
    t = plan.source
    day = plan.as_of
    cut = plan.known_at or day
    rows = []
    registers = {
        r["instrument"]
        for s in REGISTERS
        for r in effective(data.get(s, []), day, cut, ("instrument",))
        if status(r, day) == "active"
    }
    branches = {
        r["account"]: r["branch"]
        for r in data.get("branches", [])
        if active(r, day, cut)
    }
    currencies = {
        r["account"]: r["currency"]
        for r in data.get("accounts", [])
        if r["recorded"][:10] <= cut
    }
    histories = defaultdict(list)
    statements = {}
    if t == "accounts" and "postings" in data:
        from .semantics import evidence_ledger

        for p in data["postings"]:
            histories[p["account"]].append(p)
        statements = {
            p["account"]: p
            for p in effective(data["statements"], day, cut, ("account", "close_day"))
            if p["close_day"] == day
        }
    keys = [k for k in KEYS[t] if k != "recorded"]
    for r in effective(data[t], day, cut, keys):
        if (
            t in ("accounts", "lines", "sureties", "trades")
            and r[FIELDS[t][0]] not in registers
        ):
            continue
        if t == "accounts":
            r["branch"] = branches[r["account"]]
            if "postings" in data:
                r["balance"], _, r["basis"] = evidence_ledger(
                    r,
                    statements.get(r["account"]),
                    histories[r["account"]],
                    day,
                    cut,
                    True,
                )
        if t == "statements":
            r["currency"] = currencies[r["account"]]
        if t in REGISTERS:
            r["status"] = status(r, day)
        if t in ("postings", "marks", "fx", "statements", "ratings", "pledges"):
            fld = {
                "postings": "booked" if plan.date_basis == "booking" else "value_day",
                "statements": "close_day",
                "ratings": "effective",
            }.get(t, "valued")
            if not (plan.since or START) <= r[fld][:10] <= day:
                continue
        k = tuple(r[key] for key in keys)
        r["_key"] = (t, k[0] if len(k) == 1 else k)
        rows.append(r)
    return SimpleNamespace(
        rows={t: rows},
        packet=packet,
        links=defaultdict(dict),
        book=0,
        missing=0,
        unassigned=0,
    )
