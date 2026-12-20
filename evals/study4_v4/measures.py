"""Versioned measures. Operate only on explicitly selected evidence."""

from .contract import DAY, Invalid, active

VERSION = "3.2.1"
NAMES = ["facilities", "derivatives", "guarantees", "collateral", "gross", "excess"]


def compute(name, refs, records, links):
    if name not in NAMES or not refs:
        raise Invalid("select a known measure and evidence")
    selected = {k: records[k] for k in refs}

    def rows(t):
        return [(k, r) for k, r in selected.items() if k.startswith(t + ":")]

    fx = {
        r["ccy"]: (r["usd_per_10000"], k)
        for k, r in rows("fx")
        if r["rate_date"] == DAY
    }
    used = set()
    totals = {}
    issues = []

    def usd(amount, ccy):
        rate, ref = fx[ccy]
        if rate <= 0:
            raise Invalid("invalid rate")
        used.add(ref)
        return (amount * rate + 500000) // 1000000

    if name in ("facilities", "gross", "excess"):
        drawn = unused = 0
        matched = set()
        seen = set()
        for k, r in rows("lines"):
            ref = r["servicing_ref"]
            legs = [(a, v) for a, v in rows("accounts") if v["loan_ref"] == ref]
            who = links.get(("borrowers", r["borrower_id"]))
            if ref in seen:
                raise Invalid("duplicate servicing reference")
            seen.add(ref)
            if not (legs and who) or any(
                links.get(("customers", v["cif"])) != who
                or v["ccy"] != r["currency"]
                or v["opened"] > DAY
                for _, v in legs
            ):
                issues.append(k)
                continue
            balance = sum(v["closing_minor"] for _, v in legs)
            if balance > r["committed_minor"]:
                raise Invalid("overdrawn")
            amount = usd(balance, r["currency"])
            drawn += amount
            unused += usd(r["committed_minor"], r["currency"]) - amount
            used.update((k, "id:borrowers:" + r["borrower_id"]))
            matched.update(a for a, v in legs)
            used.update("id:customers:" + v["cif"] for a, v in legs)
        issues.extend(k for k, v in rows("accounts") if k not in matched)
        used.update(matched)
        totals.update(drawn_usd=drawn, unused_usd=unused)
    if name in ("derivatives", "gross", "excess"):
        marks = {}
        for k, r in rows("marks"):
            if r["mark_date"] <= DAY and (
                r["trade_id"] not in marks
                or marks[r["trade_id"]][1]["mark_date"] < r["mark_date"]
            ):
                marks[r["trade_id"]] = (k, r)
        amount = 0
        for k, r in marks.values():
            if r["mark_date"] != DAY:
                issues.append(k)
            else:
                amount += usd(r["exposure_minor"], r["ccy"])
                used.add(k)
        totals["derivatives_usd"] = amount
    if name in ("guarantees", "gross", "excess"):
        amount = 0
        for k, r in rows("sureties"):
            if r["expires"] >= DAY:
                amount += usd(r["face_minor"], r["currency"])
                used.add(k)
        totals["guarantees_usd"] = amount
    if name == "collateral":
        amount = 0
        for k, r in rows("pledges"):
            if r["valued_on"] <= DAY:
                amount += usd(r["appraised_minor"], r["ccy"])
                used.add(k)
        totals["collateral_usd"] = amount
    if name in ("gross", "excess"):
        totals["gross_usd"] = sum(totals.values())
    if name == "excess":
        caps = [(k, r) for k, r in rows("ceilings") if active(r)]
        if issues or len(caps) != 1:
            raise Invalid("unresolved evidence or missing unique active limit")
        k, r = caps[0]
        totals["excess_usd"] = max(0, totals["gross_usd"] - r["cap_usd"])
        used.add(k)
    return {
        "measure": name,
        "version": VERSION,
        "selected_rows_only": True,
        "values": totals,
        "contributing": sorted(used),
        "gaps": issues,
        "scope_verified": False,
    }
