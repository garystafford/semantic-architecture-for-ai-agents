"""Integer native-unit calculations for the 2.0 internal credit policies."""

from collections import defaultdict

from . import credit_catalog as catalog
from .contract import digest, require


def exactly_one(rows):
    choices = list(rows)
    return choices[0] if len(choices) == 1 else None


def allocate(balance, legs):
    """Largest remainder by contractual share, tie-broken by obligation key."""
    weights = {r["obligation"]: r["weight_bp"] for r in legs}
    require(
        len(weights) == len(legs) and all(0 < w <= 10000 for w in weights.values()),
        "invalid allocation",
    )
    total = sum(weights.values())
    require(total <= 10000, "overallocated account")
    if balance is None or total != 10000:
        return dict.fromkeys(weights)
    out = {k: abs(balance) * w // 10000 for k, w in weights.items()}
    order = sorted(weights, key=lambda k: (-(abs(balance) * weights[k] % 10000), k))
    for k in order[: abs(balance) - sum(out.values())]:
        out[k] += 1
    return {k: v if balance >= 0 else -v for k, v in out.items()}


def add(values):
    vals = list(values)
    return None if any(x is None for x in vals) else sum(vals)


def capacity(commitment, drawn, currency, uses):
    if drawn is None or any(
        u["purpose"] not in ("reserved", "independent", "converted", "released")
        or u["currency"] != currency
        or u["amount"] < 0
        for u in uses
    ):
        return None, None, None
    reserved = sum(u["amount"] for u in uses if u["purpose"] == "reserved")
    free = commitment - drawn - reserved
    return reserved, max(free, 0), max(-free, 0)


def bank_amounts(amount, shares):
    s = exactly_one(
        r for r in shares if r["component"] == "commitment" and r["lender"] == "Harbor"
    )
    if not s or not 0 <= s["share_bp"] <= 10000:
        return None, None
    gross = (amount * s["share_bp"] + 5000) // 10000
    if s["recourse"] or not 0 <= s["retained_bp"] <= s["share_bp"]:
        return gross, None
    return gross, (amount * s["retained_bp"] + 5000) // 10000


def outstanding_cap(cap, events):
    if not cap:
        return None
    used = 0
    for e in sorted(events, key=lambda r: (r["valid_from"], r["recorded"], r["event"])):
        if e["amount"] < 0:
            return None
        if e["action"] == "payment":
            used += e["amount"]
        elif e["action"] == "reinstatement":
            used -= e["amount"]
        elif e["action"] not in ("recovery", "call"):
            return None
        if not 0 <= used <= cap["amount"]:
            return None
    return cap["amount"] - used


def recognize(principal, security, guarantee):
    if None in (principal, security, guarantee):
        return None, None
    require(min(principal, security, guarantee) >= 0, "negative protection input")
    assigned = min(principal, security)
    transferred = min(guarantee, principal - assigned)
    return transferred, principal - assigned - transferred


def decide(limit, observed, day):
    if observed is None or not limit["authority"] or limit["cap"] < 0:
        return None, "review"
    excess = max(observed - limit["cap"], 0)
    return excess, (
        "waived" if limit["waiver_until"] >= day else "breach"
    ) if excess else "within limit"


def model_result(term, margin, mark, opinion, runs, day):
    if not (
        term
        and margin
        and mark
        and opinion
        and opinion["eligible"]
        and opinion["expires"] >= day
        and opinion["basis"] == "netting"
        and opinion["jurisdiction"] == term["jurisdiction"]
        and opinion["agreement"] == term["netting"] == margin["netting"]
        and term["trade"] == mark["trade"]
        and mark["valued"] == day
        and term["currency"] == margin["currency"] == mark["currency"]
        and not margin["disputed"]
    ):
        return None
    version = digest(
        [
            [r[k] for k in catalog.FIELDS[t] if k not in catalog.TIME]
            for t, r in (
                ("trade_terms", term),
                ("margin_state", margin),
                ("fair_values", mark),
            )
        ]
    )
    replaced = {r["replaces"] for r in runs if r["decision"] in ("approved", "revoked")}
    # Version 1 of this synthetic method covers precisely one trade per set.
    return exactly_one(
        r
        for r in runs
        if r["run"] not in replaced
        and r["input_version"] == version
        and r["decision"] == "approved"
        and r["model"] == "Synthetic-PFE-1"
        and r["scenario"] == "base"
        and r["netting"] == term["netting"]
        and r["bank"] == term["bank"]
        and r["currency"] == term["currency"]
        and r["confidence"] == 9500
        and r["horizon"] == 365
        and r["amount"] >= 0
    )


def sharing(rows):
    claims = defaultdict(set)
    for r in rows:
        claims[r["asset"]].add(r["obligation"])
    return claims
