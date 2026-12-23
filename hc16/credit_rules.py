"""Integer native-unit calculations for the 2.0 internal credit policies."""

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


def capacity(commitment, drawn, currency, uses, reserved_use="reserved"):
    if drawn is None or any(
        u["purpose"] not in ("reserved", "independent", "converted", "released")
        or u["currency"] != currency
        or u["amount"] < 0
        for u in uses
    ):
        return None, None, None
    reserved = sum(u["amount"] for u in uses if u["purpose"] == reserved_use)
    free = commitment - drawn - reserved
    return reserved, max(free, 0), max(-free, 0)


def bank_amounts(amount, shares, component="commitment", bank="Harbor"):
    if amount is None:
        return None, None
    weights = [r for r in shares if r["component"] == component]
    if len(weights) > 1 and (
        sum(r["share_bp"] for r in weights) != 10000
        or len({r["lender"] for r in weights}) != len(weights)
    ):
        return None, None
    s = exactly_one(
        r for r in shares if r["component"] == component and r["lender"] == bank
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


def portfolio_result(terms, margin, marks, opinion, runs, day, rules):
    """Legal offset and imported future exposure require separate evidence."""
    if not terms or not all(marks) or not opinion or not margin:
        return False, None
    terms = sorted(terms, key=lambda r: r["trade"])
    marks = sorted(marks, key=lambda r: r["trade"])
    first = terms[0]
    if not (
        opinion["eligible"]
        and opinion["expires"] >= day
        and opinion["basis"] == rules["nettingBasis"]
        and opinion["jurisdiction"] == first["jurisdiction"]
        and opinion["agreement"] == first["netting"] == margin["netting"]
        and first["currency"] == margin["currency"]
        and not margin["disputed"]
        and len(marks) == len(terms)
        and all(
            t["trade"] == v["trade"]
            and v["valued"] == day
            and v["currency"] == first["currency"]
            and all(
                t[f] == first[f]
                for f in (
                    "master",
                    "netting",
                    "margin",
                    "bank",
                    "jurisdiction",
                    "currency",
                )
            )
            for t, v in zip(terms, marks, strict=True)
        )
    ):
        return False, None

    def snapshot(table, r):
        return [r[k] for k in catalog.FIELDS[table] if k not in catalog.TIME]

    version = digest(
        [
            [snapshot("trade_terms", t) for t in terms],
            snapshot("margin_state", margin),
            [snapshot("fair_values", m) for m in marks],
        ]
    )
    replaced = {r["replaces"] for r in runs if r["decision"] in ("approved", "revoked")}
    run = exactly_one(
        r
        for r in runs
        if r["run"] not in replaced
        and r["input_version"] == version
        and r["decision"] == "approved"
        and r["model"] == rules["portfolioModel"]
        and r["scenario"] == "base"
        and r["netting"] == first["netting"]
        and r["bank"] == first["bank"] == rules["bank"]
        and r["currency"] == first["currency"]
        and r["confidence"] == int(rules["confidenceBP"])
        and r["horizon"] == int(rules["horizonDays"])
        and r["amount"] >= 0
    )
    return True, run


def model_result(term, margin, mark, opinion, runs, day):
    """Single trade compatibility entry for the same portfolio validation."""
    if not term or not mark:
        return None
    return portfolio_result(
        [term], margin, [mark], opinion, runs, day, catalog.policy_terms()
    )[1]
