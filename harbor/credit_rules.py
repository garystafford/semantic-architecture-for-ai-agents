"""Integer native-unit calculations for the 2.0 internal credit policies."""

from . import credit_catalog as catalog
from .contract import digest, require
from .edition import POLICY as P
from .edition import compute, qualifies, within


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
    keys = sorted(
        weights, reverse=P["rules"]["allocation"]["obligationTie"] == "descending"
    )
    order = sorted(keys, key=lambda k: -(abs(balance) * weights[k] % 10000))
    for k in order[: abs(balance) - sum(out.values())]:
        out[k] += 1
    return {k: v if balance >= 0 else -v for k, v in out.items()}


def add(values):
    vals = list(values)
    return None if any(x is None for x in vals) else sum(vals)


def capacity(commitment, drawn, currency, uses, reserved_use="reserved"):
    if drawn is None or any(
        u["purpose"] not in P["uses"] or u["currency"] != currency or u["amount"] < 0
        for u in uses
    ):
        return None, None, None
    reserved = sum(
        u["amount"]
        for u in uses
        if u["purpose"] == reserved_use
        or u["purpose"] in P["rules"]["capacity"]["extraReservedUses"]
    )
    args = {"commitment": commitment, "drawn": drawn, "reserved": reserved}
    return (
        reserved,
        compute("capacity", "available", **args),
        compute("capacity", "excess", **args),
    )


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
    gross = compute("participation", "gross", amount=amount, share_bp=s["share_bp"])
    if (
        s["recourse"] != P["participation"]["recourse"]
        or not 0 <= s["retained_bp"] <= s["share_bp"]
    ):
        return gross, None
    return gross, compute(
        "participation", "retained", amount=amount, retained_bp=s["retained_bp"]
    )


def outstanding_cap(cap, events):
    if not cap:
        return None
    used = 0
    for e in sorted(
        events,
        key=lambda r: tuple(r[k] for k in P["rules"]["protection"]["movementOrder"]),
    ):
        if e["amount"] < 0:
            return None
        factor = P["capEvents"].get(e["action"])
        if factor is None:
            return None
        used += factor * e["amount"]
        if not 0 <= used <= cap["amount"]:
            return None
    return cap["amount"] - used


def recognize(principal, security, guarantee):
    if None in (principal, security, guarantee):
        return None, None
    require(min(principal, security, guarantee) >= 0, "negative protection input")
    assigned = min(principal, security)
    args = {"guarantee": guarantee, "principal": principal, "assigned": assigned}
    transferred = compute("protection", "transfer", **args)
    return transferred, compute(
        "protection", "remaining", transferred=transferred, **args
    )


def decide(limit, observed, day):
    states = P["limit"]["states"]
    if (
        observed is None
        or not limit["authority"]
        or limit["cap"] < P["rules"]["limits"]["groupMinimum"]
    ):
        return None, states["uncertain"]
    excess = compute("limits", "excess", observed=observed, cap=limit["cap"])
    if not qualifies("limit", {"excess": excess}):
        return excess, states["within"]
    # No signed authority record is present in this inventory.
    return excess, (
        states["uncertain"]
        if within(day, limit["waiver_until"], P["rules"]["limits"]["waiverEnd"])
        else states["exceeded"]
    )


def snapshot_version(terms, margin, marks):
    import os

    if os.getenv("HARBOR_OPERATIONAL") == "1":
        from .contract import canonical

        def revision(row):
            return [row["event"], row["recorded"]]

        return canonical(
            [
                list(map(revision, sorted(terms, key=lambda t: t["trade"]))),
                revision(margin),
                list(map(revision, sorted(marks, key=lambda v: v["trade"]))),
            ]
        )
    spec = P["rules"]["snapshot"]
    tables = {"trade_terms": terms, "margin_state": [margin], "fair_values": marks}
    payload = []
    for component in spec["components"]:
        name = component["name"]
        fields = component["fields"]
        require(
            fields == [k for k in catalog.FIELDS[name] if k not in catalog.TIME],
            "snapshot schema drift",
        )
        rows = tables[name]
        if name != "margin_state":
            rows = sorted(rows, key=lambda r: r[spec["orderBy"]])
        items = [[r[k] for k in fields] for r in rows]
        payload.append(items[0] if name == "margin_state" else items)
    return digest(payload)


def portfolio_result(terms, margin, marks, opinion, runs, day, rules):
    """Legal offset and imported future exposure require separate evidence."""
    evidence = {
        "terms": terms,
        "marks": marks and all(marks),
        "opinion": opinion,
        "margin": margin,
    }
    if not all(evidence[key] for key in P["rules"]["netting"]["required"]):
        return False, None
    terms = sorted(terms, key=lambda r: r["trade"])
    marks = sorted(marks, key=lambda r: r["trade"])
    first = terms[0]
    if not (
        qualifies(
            "offset",
            dict(
                opinion,
                marginNet=margin["netting"],
                marginCurrency=margin["currency"],
                disputed=margin["disputed"],
            ),
            day=day,
            nettingBasis=rules["nettingBasis"],
            jurisdiction=first["jurisdiction"],
            netting=first["netting"],
            currency=first["currency"],
        )
        and len(marks) == len(terms)
        and all(
            t["trade"] == v["trade"]
            and v["valued"] == day
            and v["currency"] == first["currency"]
            and all(t[f] == first[f] for f in P["derivatives"]["attributes"])
            for t, v in zip(terms, marks, strict=True)
        )
    ):
        return False, None

    version = snapshot_version(terms, margin, marks)
    replaced = {
        r["replaces"] for r in runs if r["decision"] in P["derivatives"]["replaces"]
    }
    run = exactly_one(
        r
        for r in runs
        if r["run"] not in replaced
        and qualifies(
            "run",
            r,
            threshold=P["derivatives"]["threshold"],
            version=version,
            decision=P["derivatives"]["decision"],
            portfolioModel=rules["portfolioModel"],
            scenario=P["derivatives"]["scenario"],
            netting=first["netting"],
            bank=rules["bank"],
            legalBank=first["bank"],
            currency=first["currency"],
            confidenceBP=int(rules["confidenceBP"]),
            horizonDays=int(rules["horizonDays"]),
        )
    )
    return True, run


def model_result(term, margin, mark, opinion, runs, day):
    """Single trade compatibility entry for the same portfolio validation."""
    if not term or not mark:
        return None
    return portfolio_result(
        [term], margin, [mark], opinion, runs, day, catalog.policy_terms()
    )[1]
