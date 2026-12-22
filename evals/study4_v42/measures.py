"""Reusable, date-scoped calculations. No question IDs, group lists or stress loops."""

from collections import defaultdict
from fractions import Fraction
import networkx as nx
import polars as pl
from .relations import REFS
from .contract import Invalid, PRIOR, TODAY, SHOCK

C = pl.col
META = {
    "gross": (
        "Finance",
        "entity",
        "USD",
        "lines accounts marks sureties fx identity, plus history terms at prior close",
        "Drawn plus all undrawn, positive marks and separate issued obligations. Facility and instrument rounding.",
    ),
    "facilities": (
        "Finance",
        "facility",
        "USD",
        "lines accounts fx identity, plus history terms at prior close",
        "Sum linked accounts once per facility before FX conversion.",
    ),
    "limits": (
        "Credit risk",
        "subject and scope",
        "USD",
        "ceilings limits waivers identity",
        "Dated effective ceiling with matching approved replacements.",
    ),
    "calls": (
        "Lending",
        "contract",
        "USD",
        "selected request relation",
        "Select contract_id and failed (boolean), optionally used_pool and used_principal in USD. Dated external contracts, enforceability and principal checked against source. Respect residual capacity and priority. Equal ranks pro rata by capped demand.",
    ),
    "protection": (
        "Secured lending",
        "claim",
        "USD",
        "selected request relation",
        "Select claim IDs (lien_id or trade claim_id as claim), or contract_id for guarantees. Revalue at the close, apply contractual eligibility, rank and capacity. Include every competing claim.",
    ),
    "net": (
        "Credit risk",
        "entity",
        "USD",
        "selected request relation",
        "key, gross and allocated protection. Net usage is floored at zero.",
    ),
    "share": (
        "Concentration",
        "group, role and partner",
        "fraction",
        "flows commercial identity ownership",
        "Receipts or spending for the year by transaction-date owner. Closing funding by provider. Zero denominators inapplicable.",
    ),
}


def glossary():
    return {
        k: dict(
            version="42.1",
            owner=v[0],
            grain=v[1],
            dimensions=[v[1], "as_of"],
            cardinality={
                "gross": "many instruments to one entity",
                "facilities": "many accounts to one line",
                "limits": "at most one applicable replacement per approval",
                "share": "many flows to one group, role and partner",
                "net": "one per selected key",
                "calls": "contract to one principal and one pool",
                "protection": "many claims per pool and obligation",
            }[k],
            incompatible="Mixed dates, other dimensions and additive snapshots are unsupported.",
            drill_through="Use evidence on a result row for source keys.",
            omissions="Do not release uncertain amounts. Inspect review flags or rejected inputs.",
            unit=v[2],
            sources={
                "calls": "support, lines, accounts, parties, ownership, identity, fx",
                "protection": "contracts or liens, pledges, trading claims, marks, identity, accounts, lines and fx",
                "net": "selected gross and allocated protection",
            }.get(k, v[3]),
            definition=v[4],
            dates=(
                [PRIOR, TODAY]
                if k in ("gross", "facilities", "limits")
                else [TODAY, SHOCK] if k == "calls" else [TODAY]
            ),
        )
        for k, v in META.items()
    }


def join(left, right, key, how="left", many=False):
    if not many and right.select(key).is_duplicated().any():
        raise Invalid("ambiguous measure dimension")
    z = left.join(right.rename({REFS: "__refs2"}), on=key, how=how)
    return z.with_columns(
        pl.concat_list(
            REFS, C("__refs2").fill_null(pl.lit([], dtype=pl.List(pl.String)))
        ).alias(REFS)
    ).drop("__refs2")


def refs():
    return C(REFS).explode(empty_as_null=True).drop_nulls().unique().alias(REFS)


def usd(field):
    return (C(field) * C("usd_per_10000") + 500000) // 1000000


def directory(t, name, idcol):
    return (
        t["identity"]
        .filter((C("directory") == name) & (C("status") == "matched"))
        .select(C("local_id").alias(idcol), "kyc", REFS)
    )


def prices(t, d):
    return (
        t["fx"]
        .filter((C("rate_date") == d) & (C("usd_per_10000") > 0))
        .select("ccy", "usd_per_10000", REFS)
    )


def facilities(t, d):
    f = t["lines"].select(
        "line_id",
        "borrower_id",
        C("servicing_ref").alias("loan_ref"),
        C("currency").alias("ccy"),
        "committed_minor",
        REFS,
    )
    a = (
        t["accounts"]
        .filter(C("opened") <= d)
        .select("account", "cif", "loan_ref", "ccy", "closing_minor", REFS)
    )
    if d == PRIOR:
        f = join(
            f.drop("committed_minor"),
            t["terms"]
            .filter(C("as_of") == d)
            .select("line_id", "committed_minor", REFS),
            "line_id",
        )
        a = join(
            a.drop("closing_minor"),
            t["history"]
            .filter(C("as_of") == d)
            .select("account", C("balance_minor").alias("closing_minor"), REFS),
            "account",
        )
    a = join(a, directory(t, "customers", "cif"), "cif")
    a = a.group_by("loan_ref").agg(
        C("kyc").first().alias("holder"),
        C("ccy").first().alias("currency"),
        (
            C("kyc").is_null().any()
            | (C("kyc").n_unique() != 1)
            | (C("ccy").n_unique() != 1)
            | C("closing_minor").is_null().any()
        ).alias("conflict"),
        C("closing_minor").sum().alias("drawn_minor"),
        refs(),
    )
    f = join(
        join(
            join(f, directory(t, "borrowers", "borrower_id"), "borrower_id"),
            a,
            "loan_ref",
        ),
        prices(t, d),
        "ccy",
    )
    good = (
        (C("kyc") == C("holder"))
        & (C("ccy") == C("currency"))
        & (~C("conflict"))
        & (C("drawn_minor") <= C("committed_minor"))
        & C("usd_per_10000").is_not_null()
    ).fill_null(False)
    return f.select(
        "kyc",
        "line_id",
        pl.when(good).then(usd("drawn_minor")).alias("drawn"),
        pl.when(good)
        .then(usd("committed_minor") - usd("drawn_minor"))
        .alias("undrawn"),
        (~good).alias("review"),
        REFS,
    )


def concerns(t, d):
    # Recheck financial references at this date. Carry candidate IDs with proof.
    candidates = t["identity"].filter(C("status") == "concern")
    out = []
    for directory_name, field, rows in (
        ("customers", "cif", t["accounts"].filter(C("opened") <= d)),
        ("borrowers", "borrower_id", t["lines"]),
        ("borrowers", "obligor", t["sureties"].filter(C("expires") >= d)),
        ("counterparties", "cp_id", t["marks"]),
    ):
        a = candidates.filter(C("directory") == directory_name).select(
            "kyc", C("local_id").alias(field), REFS
        )
        out.append(
            join(a, rows.select(field, REFS), field, how="inner", many=True).select(
                "kyc", pl.lit(True).alias("review"), REFS
            )
        )
    return pl.concat(out)


def gross(t, d):
    f = facilities(t, d).drop("line_id")
    marks = t["marks"]
    if marks.select("trade_id").is_duplicated().any():
        raise Invalid("multiple marks for a trade on this close")
    z = join(
        join(marks, directory(t, "counterparties", "cp_id"), "cp_id"),
        prices(t, d),
        "ccy",
    )
    m = z.select(
        "kyc",
        usd("exposure_minor").clip(lower_bound=0).alias("derivatives"),
        (
            C("kyc").is_null() | C("usd_per_10000").is_null() | (C("mark_date") != d)
        ).alias("review"),
        REFS,
    )
    g = join(
        join(
            t["sureties"].filter(C("expires") >= d).rename({"currency": "ccy"}),
            directory(t, "borrowers", "obligor"),
            "obligor",
        ),
        prices(t, d),
        "ccy",
    )
    issued = g.select(
        "kyc",
        pl.when(pl.lit(d == TODAY)).then(usd("face_minor")).alias("issued"),
        pl.lit(d == PRIOR).alias("missing_inception"),
        (C("kyc").is_null() | C("usd_per_10000").is_null() | pl.lit(d == PRIOR)).alias(
            "review"
        ),
        REFS,
    )
    cols = ["drawn", "undrawn", "derivatives", "issued"]
    z = (
        pl.concat([f, m, issued, concerns(t, d)], how="diagonal_relaxed")
        .group_by("kyc")
        .agg(
            *[C(k).sum() for k in cols],
            C("review").any(),
            C("missing_inception").any(),
            refs(),
        )
    )
    return z.with_columns(
        pl.when(~C("review")).then(pl.sum_horizontal(cols)).alias("gross")
    )


def effective(t, d):
    valid = (C("valid_from") <= d) & (C("valid_until") >= d)
    b = (
        t["ceilings"]
        .filter(valid)
        .select(
            C("policy_id").alias("limit_id"),
            "subject_id",
            pl.lit("group").alias("scope"),
            pl.lit("approved").alias("status"),
            C("cap_usd").alias("amount_usd"),
            REFS,
        )
    )
    l = pl.concat(
        [b, t["limits"].filter(valid).select(b.columns)], how="vertical_relaxed"
    )
    w = (
        t["waivers"]
        .filter(valid & (C("status") == "approved"))
        .group_by("limit_id", "subject_id", "scope")
        .agg(
            C("amount_usd").first().alias("replacement"),
            C("effect").first(),
            pl.len().alias("approvals"),
            refs(),
        )
    )
    l = join(
        join(l, w, ["limit_id", "subject_id", "scope"]),
        directory(t, "subjects", "subject_id"),
        "subject_id",
    )
    conflict = (
        C("kyc").is_null()
        | (pl.len().over("kyc", "scope") > 1)
        | (C("approvals").fill_null(0) > 1)
        | (C("effect").fill_null("replace") != "replace")
        | ~C("status").is_in(["approved", "exempt", "unlimited"])
    )
    return l.with_columns(
        conflict.alias("review"),
        pl.when(~conflict & (C("status") == "approved"))
        .then(C("replacement").fill_null(C("amount_usd")))
        .alias("effective_usd"),
    )


def allocations(rows, recorded=False):
    """Integral bipartite allocation. Preserve higher-ranked awards. Stable remainder order."""
    pools = {}
    obligations = {}
    demands = {}
    total = {}
    labels = {}
    priority = defaultdict(list)
    for r in rows:
        i = r["claim"]
        p = r["pool"]
        o = r["obligation"]
        if i in total or not i or not p or not o:
            raise Invalid("duplicate or empty key")
        for col in ("capacity", "demand", "cap", "rank") + (
            ("recognized",) if recorded else ()
        ):
            if type(r[col]) != int or r[col] < 0:
                raise Invalid("nonnegative whole amounts required")
        if (
            pools.setdefault(p, r["capacity"]) != r["capacity"]
            or obligations.setdefault(o, r["demand"]) != r["demand"]
        ):
            raise Invalid("inconsistent capacity")
        labels[i] = (p, o)
        total[i] = 0
        if r["eligible"]:
            demands[i] = min(
                r["cap"], r["demand"], r["recognized"] if recorded else r["cap"]
            )
            priority[0 if recorded else r["rank"]].append(i)
    for rank in sorted(priority):
        ids = sorted(priority[rank], key=lambda i: (*labels[i], i))
        for i in ids:
            demands[i] = min(demands[i], obligations[labels[i][1]])
        # Connected components prevent interaction between unrelated pools.
        G = nx.Graph()
        for i in ids:
            p, o = labels[i]
            G.add_edge(("p", p), ("o", o))
        index = {n: k for k, c in enumerate(nx.connected_components(G)) for n in c}
        parts = defaultdict(list)
        for i in ids:
            parts[index["p", labels[i][0]]].append(i)
        for part in parts.values():

            def issue(i, n):
                p, o = labels[i]
                pools[p] -= n
                obligations[o] -= n
                total[i] += n

            if len(part) == 1:
                i = part[0]
                p, o = labels[i]
                issue(i, min(pools[p], obligations[o], demands[i]))
                continue
            # First establish the joint maximum. Fair shares split equal-ranking demand.
            F = nx.DiGraph()
            for i in part:
                p, o = labels[i]
                F.add_edge("src", ("p", p), capacity=pools[p])
                F.add_edge(("p", p), ("i", i), capacity=demands[i])
                F.add_edge(("i", i), ("o", o), capacity=demands[i])
                F.add_edge(("o", o), "end", capacity=obligations[o])
            target, _ = nx.maximum_flow(F, "src", "end")
            left = target
            while left:
                active = [
                    i
                    for i in part
                    if demands[i] > total[i]
                    and pools[labels[i][0]]
                    and obligations[labels[i][1]]
                ]
                if not active:
                    break
                weights = {i: demands[i] - total[i] for i in active}

                def weight(i, j, weights=weights, active=active):
                    return sum(
                        weights[k] for k in active if labels[k][j] == labels[i][j]
                    )

                quota = {
                    i: min(
                        Fraction(weights[i]),
                        Fraction(weights[i] * pools[labels[i][0]], weight(i, 0)),
                        Fraction(weights[i] * obligations[labels[i][1]], weight(i, 1)),
                    )
                    for i in active
                }
                for i in active:
                    issue(i, int(quota[i]))
                    left -= int(quota[i])
                for i in sorted(
                    active, key=lambda i: (int(quota[i]) - quota[i], *labels[i], i)
                ):
                    p, o = labels[i]
                    if (
                        left
                        and pools[p]
                        and obligations[o]
                        and total[i] < demands[i]
                        and quota[i] % 1
                    ):
                        issue(i, 1)
                        left -= 1
            if left:
                # Keep the maximum feasible amount, minimizing the displacement
                # of proportional awards. Use stable claim order for equal costs.
                tie = nx.DiGraph()
                for u, v, attrs in F.edges(data=True):
                    if v[0] != "i":
                        tie.add_edge(u, v, **attrs)
                for j, i in enumerate(part):
                    u = ("p", labels[i][0])
                    v = ("i", i)
                    for kind, cap, cost in [
                        ("base", total[i], 0),
                        ("extra", demands[i] - total[i], target * (len(part) + 1) + 1),
                    ]:
                        via = (kind, i)
                        tie.add_edge(u, via, capacity=cap, weight=cost + j)
                        tie.add_edge(via, v, capacity=cap)
                opt = nx.max_flow_min_cost(tie, "src", "end")
                for i in part:
                    issue(i, opt["i", i]["o", labels[i][1]] - total[i])
    return total


def allocate(frame, calls):
    rows = frame.to_dicts()
    # Each amount depends on the competing claims as well as its own contract.
    graph = nx.Graph()
    for r in rows:
        graph.add_edge(("p", r["pool"]), ("o", r["obligation"]))
    parts = {n: j for j, c in enumerate(nx.connected_components(graph)) for n in c}
    refs_by_part = defaultdict(list)
    for r in rows:
        refs_by_part[parts["p", r["pool"]]].extend(r[REFS])
    blocked = {parts["p", r["pool"]] for r in rows if r.get("review")}
    valid = [r for r in rows if parts["p", r["pool"]] not in blocked]
    a = allocations(valid)
    b = allocations(valid, True) if "recognized" in frame.columns else None
    for r in rows:
        r["review"] = parts["p", r["pool"]] in blocked
        r[REFS] = refs_by_part[parts["p", r["pool"]]]
        r["allocation"] = a.get(r["claim"])
        if calls:
            r["charge"] = 0 if r["failed"] else r["allocation"]
            r["uncollectible"] = r["allocation"] - r["charge"]
        if b is not None:
            r["feasible"] = b.get(r["claim"])
    return (
        pl.DataFrame(rows, infer_schema_length=None)
        if rows
        else frame.with_columns(pl.lit(0).alias("allocation"))
    )


def net(frame):
    if (
        frame["key"].null_count()
        or frame.filter((C("gross") < 0) | (C("protection") < 0)).height
    ):
        raise Invalid("missing key or negative usage")
    if frame["key"].n_unique() != frame.height:
        raise Invalid("duplicate net key")
    return frame.with_columns(
        (C("gross") - C("protection")).clip(lower_bound=0).alias("net")
    )


def shares(t, controls):
    f = join(t["flows"], directory(t, "customers", "cif"), "cif")
    partners = t["commercial"].select(
        "alias_id", "role", C("party_id").alias("kyc"), "external_id", REFS
    )
    f = join(f, partners, ["alias_id", "role", "kyc"])
    # The dated controlling group comes from the same ownership graph as B.
    f = join(f, controls, ["kyc", "event_date"])
    f = f.filter(
        (C("event_date") > PRIOR)
        & (C("event_date") <= TODAY)
        & ((C("role") != "funding") | (C("event_date") == TODAY))
    )
    z = f.group_by("group", "role", "external_id").agg(
        C("usd").sum().alias("numerator"), refs()
    )
    totals = z.group_by("group", "role").agg(
        C("numerator").sum().alias("denominator"), refs()
    )
    z = join(z, totals, ["group", "role"])
    return z.with_columns(
        pl.when(C("denominator") > 0)
        .then(C("numerator") / C("denominator"))
        .alias("share"),
        (C("external_id").is_null() | C("group").is_null()).alias("review"),
    )


def protection(f, t, day, calls):
    """Only selected keys and stress state are supplied by the analyst."""
    close = TODAY if day == SHOCK else day
    if (
        "as_of" in f
        and f.filter(~C("as_of").is_in([day, close]) | C("as_of").is_null()).height
    ):
        raise Invalid("state date")
    debts = facilities(t, close).select(
        "line_id", C("drawn").alias("demand"), C("kyc").alias("borrower"), REFS
    )
    if "contract_id" in f:
        keep = ["contract_id", REFS] + [
            c for c in ("failed", "used_pool", "used_principal") if c in f
        ]
        z = join(f.select(keep), t["support"], "contract_id")
        z = join(
            join(z, debts, "line_id"),
            directory(t, "borrowers", "provider_id"),
            "provider_id",
        )
        if z.filter(
            C("kyc").is_null() | C("borrower").is_null() | C("demand").is_null()
        ).height:
            raise Invalid("unresolved party or principal")
        z = join(
            z,
            t["groups"].rename({"kyc": "borrower", "group": "borrower_group"}),
            "borrower",
        )
        z = join(z, t["groups"], "kyc")
        if z.filter(C("group").is_null() | C("borrower_group").is_null()).height:
            raise Invalid("unresolved group")
        cap = C("pool_cap_usd") - (C("used_pool") if "used_pool" in z else 0)
        debt = C("demand") - (C("used_principal") if "used_principal" in z else 0)
        if z.filter((cap > C("pool_cap_usd")) | (debt > C("demand"))).height:
            raise Invalid("negative prior usage")
        z = z.with_columns(
            C("contract_id").alias("claim"),
            C("pool_id").alias("pool"),
            C("line_id").alias("obligation"),
            cap.alias("capacity"),
            debt.alias("demand"),
            C("cap_usd").alias("cap"),
            C("priority").alias("rank"),
            (
                (C("enforceable") == 1)
                & (C("valid_from") <= day)
                & (C("valid_until") >= day)
                & (C("group") != C("borrower_group"))
            ).alias("eligible"),
        )
        if calls and (
            "failed" not in z
            or z["failed"].dtype != pl.Boolean
            or z["failed"].null_count()
        ):
            raise Invalid("failed provider status required")
    else:
        if calls:
            raise Invalid("contract_id required")
        liens = t["liens"].filter(C("as_of") == close)
        base = join(join(liens, t["pledges"], "pledge_id"), prices(t, close), "ccy")
        a = base.select(
            "asset_ref",
            "pledge_id",
            "valued_on",
            usd("appraised_minor").alias("appraisal"),
            REFS,
        ).unique(subset=["asset_ref", "pledge_id"])
        fields = [
            "claim",
            "asset_ref",
            "obligation",
            "rank_no",
            "haircut_bp",
            "enforceable",
            "recognized_usd",
            "demand",
            REFS,
        ]
        loans = (
            join(liens, debts, "line_id")
            .rename({"lien_id": "claim", "line_id": "obligation"})
            .select(fields)
        )
        trades = join(t["marks"], prices(t, close), "ccy").select(
            "trade_id", usd("exposure_minor").clip(lower_bound=0).alias("demand"), REFS
        )
        secured = (
            join(t["security"].filter(C("as_of") == close), trades, "trade_id")
            .rename({"claim_id": "claim", "trade_id": "obligation"})
            .select(fields)
        )
        z = join(
            join(f.select("claim", REFS), pl.concat([loans, secured]), "claim"),
            a,
            "asset_ref",
        )
        if z["asset_ref"].null_count() or z["claim"].n_unique() != z.height:
            raise Invalid("missing or repeated claim")
        z = z.with_columns(
            (
                C("appraisal").is_null()
                | C("demand").is_null()
                | C("valued_on").is_null()
                | (C("valued_on") > close)
                | C("recognized_usd").is_null()
                | (C("recognized_usd") < 0)
            ).alias("review"),
            C("asset_ref").alias("pool"),
            ((C("appraisal") * (10000 - C("haircut_bp")) + 5000) // 10000).alias(
                "capacity"
            ),
            C("demand").alias("cap"),
            C("rank_no").alias("rank"),
            (C("enforceable") == 1).alias("eligible"),
            C("recognized_usd").alias("recognized"),
        )
    return allocate(z, calls)
