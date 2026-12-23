"""Governed credit views. Work on the union of verified records before filtering."""

import json
from collections import defaultdict
from contextlib import closing
from datetime import date, timedelta
from time import monotonic
from urllib.parse import unquote

from . import credit_catalog as catalog
from .contract import (
    FIELDS,
    SOURCE,
    active,
    amount,
    digest,
    effective,
    group,
    require,
    status,
)
from .credit_rules import (
    add,
    allocate,
    bank_amounts,
    capacity,
    decide,
    exactly_one,
    model_result,
    outstanding_cap,
    recognize,
    sharing,
)
from .graph import direct
from .native import Reader
from .semantics import evidence_ledger, ownership

POOL = "lines facility_register accounts statements postings obligations servicing uses participations borrowers parties"
INPUTS = {
    "credit_links": set(catalog.PATHS),
    "credit_obligations": set(POOL.split()),
    "facility_capacity": set(POOL.split()),
    "protection": set(
        (
            POOL
            + " coverages roles_on_contract caps cap_events interests opinions pledges margin_state"
        ).split()
    ),
    "group_decisions": set(
        (
            POOL
            + " credit_limits perimeters edges declarations subjects fx dependencies"
        ).split()
    ),
    "counterparty_risk": {
        "trade_terms",
        "trades",
        "trade_register",
        "margin_state",
        "fair_values",
        "opinions",
        "risk_runs",
        "counterparties",
        "parties",
    },
}


def verify_paths(graph, release, table, events):
    """Use published endpoints only after independently proving complete coverage."""
    name = catalog.BASE + release + ":" + table
    keys = catalog.FIELDS[table]
    bindings = {
        p: (c, target) for t, k, c, target, p in catalog.bindings() if t == table
    }
    # A missing or mistyped relationship in the deployed ontology must block
    # this view even when all of the underlying source values are still present.
    domain = catalog.BASE + catalog.PATHS[table][0]
    ranges = " ".join(
        f"(<{p}> <{catalog.BASE + target}>)" for p, (_, target) in bindings.items()
    )
    result = graph.run(f"""PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
        SELECT ?s ?r ?o WHERE {{
          VALUES (?r ?range) {{ {ranges} }}
          GRAPH <urn:hc16:ontology> {{
            ?r a <http://www.w3.org/2002/07/owl#ObjectProperty> ;
                rdfs:domain <{domain}> ; rdfs:range ?range .
          }}
          GRAPH <{name}> {{?s ?r ?o}}
        }}""")
    expected = set(catalog.links(table, events))
    require(
        len(result) == len(expected) and set(result) == expected,
        "unverified " + table + " graph",
    )
    nodes = {}
    for node, prop, endpoint in result:
        col, _target = bindings[prop]
        k = tuple(unquote(x) for x in node.split("/")[1:])
        nodes.setdefault(k, {})[col] = unquote(endpoint.split("/")[-1])
    for r in events:
        key = tuple(r[f] for f in [keys[0], *catalog.TIME])
        r.update(nodes[key])
    return nodes


def rows_at(data, day, cut):
    result = {}
    for name, rows in data.items():
        cols = catalog.FIELDS.get(name, FIELDS.get(name))
        key = (cols[0],)
        if name == "statements":
            key = ("account", "close_day")
        if name == "fx":
            key = ("currency", "quote", "valued", "rate_type")
        if name == "pledges":
            key = ("pledge", "valued")
        if name in ("edges", "postings"):
            result[name] = [r for r in rows if r["recorded"][:10] <= cut]
            continue
        result[name] = effective(rows, day, cut, key)
    return result


def index(rows, key):
    result = {r[key]: r for r in rows}
    require(len(result) == len(rows), "nonunique " + key)
    return result


def ids(ix, day, cut):
    result = {}
    for d, k, v, choices, recorded in ix.execute(
        """select directory,local_id,kyc,options,recorded from decisions
        where valid_from<=? and valid_until>=? and substr(recorded,1,10)<=? order by recorded""",
        (day, day, cut),
    ):
        result[d, k] = v or None
        result[d, k, "possible"] = set(json.loads(choices)) if not v else {v}
    return result


def record(key, subjects, evidence, **fields):
    return dict(
        fields, _id=key, _subjects=set(subjects) - {None, ""}, _evidence=evidence
    )


def positions(data, identity, day, cut, manifest):
    """Reconcile accounts at their own grain. An unknown leg is never a zero."""
    totals = index([s for s in data["statements"] if s["close_day"] == day], "account")
    accts = index(data["accounts"], "account")
    postings = group(data["postings"], "account")
    coverage = manifest.get("entry_controls", {}).get(day, {})
    split = defaultdict(list)
    for account, legs in group(data["servicing"], "account").items():
        a = accts.get(account)
        if not a or not a["opened"] <= day <= a["closed"]:
            continue
        closing = totals.get(account)
        if account in coverage:
            require(
                coverage[account]
                == sum(e["booked"][:10] <= day for e in postings[account]),
                "incomplete account history",
            )
        _, certified, _ = evidence_ledger(
            a,
            closing,
            postings[account],
            day,
            cut,
            closing is not None or account in coverage,
            manifest.get("admit_reconstruction", False),
        )
        portions = allocate(certified, legs)
        for k, v in portions.items():
            split[k].append((account, v, a["currency"], a["bridge"]))
    regs = index(
        [r for r in data["facility_register"] if status(r, day) == "active"],
        "instrument",
    )
    obligations = group(data["obligations"], "facility")
    uses = group(data["uses"], "pool")
    parts = group(data["participations"], "facility")
    result, debts = {}, {}
    for line in data["lines"]:
        f = line["facility"]
        if f not in regs:
            continue
        party = identity.get(("borrowers", line["borrower_id"]))
        currency = line["currency"]
        obs = obligations[f]
        amounts = []
        pools = {x["pool"] for x in obs}
        require(len(pools) <= 1, "multiple pools require an allocation rule")
        for o in obs:
            oid = o["obligation"]
            legs = split[oid]
            balance = (
                add(v for _, v, c, b in legs)
                if legs
                and all(c == currency and b == line["bridge"] for _, v, c, b in legs)
                else None
            )
            amounts.append(balance)
            debtor = identity.get(("borrowers", o["borrower_id"]))
            debts[oid] = record(
                oid,
                [f, oid, debtor, o["borrower_id"], *(a for a, *_ in legs)],
                {"accounts": [a for a, *_ in legs], "lines": [f], "obligations": [oid]},
                obligation=oid,
                facility=f,
                borrower=o["borrower_id"],
                party=debtor,
                creditor=o["creditor"],
                liability=o["liability"],
                currency=currency,
                principal_minor=balance,
                status="verified" if balance is not None and debtor else "incomplete",
            )
        drawn = add(amounts) if obs else None
        limit = line["committed"]
        charges = uses[next(iter(pools))] if pools else []
        reserved, free, excess = capacity(limit, drawn, currency, charges)
        share, retained = bank_amounts(limit, parts[f])
        result[f] = record(
            f,
            [party, line["borrower_id"], f, *[o["obligation"] for o in obs]],
            {
                "lines": [f],
                "obligations": [o["obligation"] for o in obs],
                "uses": [u["event"] for u in charges],
                "accounts": [a for o in obs for a, *_ in split[o["obligation"]]],
                "participations": [x["event"] for x in parts[f]],
            },
            facility=f,
            borrower=line["borrower_id"],
            party=party,
            currency=currency,
            commitment_minor=limit,
            drawn_minor=drawn,
            reserved_minor=reserved,
            available_minor=free,
            excess_minor=excess,
            bank_share_minor=share,
            retained_minor=retained,
            status="verified"
            if party and None not in (free, share, retained)
            else "incomplete",
        )
    return result, debts


def protection(data, debts, day):
    registry = index(data["parties"], "registration")
    caps = index(data["caps"], "cap_id")
    roles = group(data["roles_on_contract"], "agreement")
    policies = group(data["opinions"], "agreement")
    events = group(data["cap_events"], "cap_id")
    interests = group(data["interests"], "obligation")
    other = sharing(data["interests"])
    margin = {m["asset"] for m in data["margin_state"]}
    pledge = group(data["pledges"], "pledge")
    competing = group(data["coverages"], "obligation")
    for cap_id, links in group(data["coverages"], "cap_id").items():
        g = exactly_one({r["agreement"] for r in links})
        cap = caps.get(cap_id)
        require(cap and g, "unresolved contractual coverage")
        provider = exactly_one(
            r["participant"] for r in roles[g] if r["role"] == "provider"
        )
        beneficiary = exactly_one(
            r["participant"] for r in roles[g] if r["role"] == "beneficiary"
        )
        legal = registry.get(provider, {})
        obs = {r["obligation"] for r in links}
        borrowers = {debts[o]["party"] for o in obs if o in debts}
        known = all(o in debts and debts[o]["currency"] == cap["currency"] for o in obs)
        covered = add(debts[o]["principal_minor"] for o in obs) if known else None
        balance = outstanding_cap(cap, events[cap_id])
        if (
            covered is not None
            and all(
                0 <= r["percent_bp"] <= 10000 and r["component"] == "principal"
                for r in links
            )
            and len(obs) == len(links)
        ):
            eligible = sum(
                debts[r["obligation"]]["principal_minor"] * r["percent_bp"] // 10000
                for r in links
            )
        else:
            eligible = None
        contractual = (
            min(eligible, balance)
            if None not in (eligible, balance)
            and legal
            and beneficiary == "Harbor"
            and cap["direction"] == "received"
            else None
        )
        # Withhold recognition whenever claims compete or legal proof is absent.
        opinion = exactly_one(policies[g])
        recognized = residual = None
        claims = [s for o in obs for s in interests[o]]
        if (
            contractual is not None
            and opinion
            and opinion["expires"] >= day
            and opinion["basis"] == "principal"
            and opinion["jurisdiction"] == "home"
            and all(
                len(competing[o]) == 1 and debts[o]["creditor"] == beneficiary
                for o in obs
            )
            and None not in borrowers
            and all(
                len(other[c["asset"]]) == 1
                and c["asset"] not in margin
                and c["currency"] == cap["currency"]
                and c["priority"] > 0
                for c in claims
            )
        ):
            secured = []
            if len({c["asset"] for c in claims}) != len(claims):
                contractual_only = True
            else:
                contractual_only = False
            for c in claims:
                value = exactly_one(
                    p
                    for p in pledge[c["pledge"]]
                    if p["valued"] == day and p["currency"] == cap["currency"]
                )
                policy = exactly_one(
                    p
                    for p in policies[c["interest"]]
                    if p["eligible"]
                    and p["basis"] == "security"
                    and p["expires"] >= day
                    and 0 <= p["haircut_bp"] <= 10000
                )
                if not value or not policy:
                    break
                secured.append(
                    min(
                        c["ceiling"],
                        value["amount"] * (10000 - policy["haircut_bp"]) // 10000,
                    )
                )
            if len(secured) == len(claims) and not contractual_only:
                recognized, residual = recognize(
                    covered, sum(secured), contractual if opinion["eligible"] else 0
                )
        yield record(
            cap_id,
            [
                g,
                cap_id,
                *obs,
                *borrowers,
                legal.get("party"),
                *[debts[o]["facility"] for o in obs if o in debts],
            ],
            {
                "agreement": [g],
                "roles": [r["assignment"] for r in roles[g]],
                "obligations": sorted(obs),
                "cap": [cap_id],
                "events": [r["event"] for r in events[cap_id]],
                "assets": [s["asset"] for s in claims],
                "provider": [legal.get("party")],
                "coverage": [r["coverage"] for r in links],
            },
            agreement=g,
            provider=legal.get("legal_name"),
            beneficiary=beneficiary,
            direction=cap["direction"],
            cap_id=cap_id,
            currency=cap["currency"],
            covered_minor=covered,
            remaining_minor=balance,
            contractual_minor=contractual,
            recognized_minor=recognized,
            residual_minor=residual,
            obligations=len(obs),
            borrowers=", ".join(sorted(b for b in borrowers if b))
            if None not in borrowers
            else None,
            status="incomplete"
            if contractual is None or None in borrowers
            else "contractual only"
            if recognized is None
            else "recognized",
        )


def portfolios(data, identity, day):
    terms = group(data["trade_terms"], "netting")
    traders = index(data["trades"], "trade")
    registered = {
        r["instrument"] for r in data["trade_register"] if status(r, day) == "active"
    }
    values = group(data["fair_values"], "trade")
    opinions = group(data["opinions"], "agreement")
    margins = group(data["margin_state"], "netting")
    results = group(data["risk_runs"], "netting")
    for net, records in terms.items():
        members = [r for r in records if r["trade"] in registered]
        if not members:
            continue
        live = {m["trade"] for m in members}
        require(len(live) == len(members), "ambiguous trade membership")
        currency = exactly_one({m["currency"] for m in members})
        party = exactly_one(
            {identity.get(("counterparties", traders[t]["cp_id"])) for t in live}
        )
        marks = [
            exactly_one(
                v for v in values[t] if v["valued"] == day and v["currency"] == currency
            )
            for t in live
        ]
        obs = [v["signed"] for v in marks if v is not None]
        run = (
            model_result(
                exactly_one(members),
                exactly_one(margins[net]),
                exactly_one(marks),
                exactly_one(opinions[net]),
                results[net],
                day,
            )
            if party
            else None
        )
        yield record(
            net,
            [party, net, *live],
            {
                "trades": sorted(live),
                "netting": [net],
                "opinions": [o["opinion"] for o in opinions[net]],
                "runs": [run["run"]] if run else [],
            },
            netting=net,
            master=exactly_one({m["master"] for m in members}),
            counterparty=party,
            currency=currency,
            trade_count=len(live),
            positive_minor=sum(max(v, 0) for v in obs)
            if len(obs) == len(live)
            else None,
            signed_minor=sum(obs) if len(obs) == len(live) else None,
            future_minor=run["amount"] if run else None,
            horizon=run["horizon"] if run else None,
            confidence=run["confidence"] if run else None,
            model=run["model"] if run else None,
            status="synthetic approved result"
            if run
            else "future exposure unavailable",
        )


def groups(data, identity, day, cut, lines, closure):
    people = index(data["parties"], "party")
    pairs = direct(data["edges"], day, cut)
    _, descendants, _ = ownership(
        people, data["edges"], data["declarations"], pairs, closure, day, cut
    )
    lists = group(data["perimeters"], "scope_id")
    rates = index(
        [
            r
            for r in data["fx"]
            if r["valued"] == day and r["quote"] == "USD" and r["rate_type"] == "close"
        ],
        "currency",
    )
    require(
        all(r["rate"] > 0 for r in rates.values())
        and rates.get("USD", {}).get("rate", 10000) == 10000,
        "invalid close rate",
    )
    decisions = group(data["credit_limits"], "scope_id")
    for scope, limits in decisions.items():
        members = lists[scope]
        subject = exactly_one(
            {identity.get(("subjects", m["subject_id"])) for m in members}
        )
        mode = exactly_one({r["mode"] for r in members})
        signed = {identity.get(("subjects", m["member_id"])) for m in members}
        controlled = {subject} | descendants[subject]
        active_set = controlled if mode == "control" else signed
        valid = (
            subject
            and mode in ("control", "connected", "list")
            and None not in active_set
            and all(
                m["decision"] == "approved"
                and m["authority"]
                and m["review_due"] >= day
                for m in members
            )
        )
        if mode == "control" and any(
            people[p]["ownership_issue"] for p in controlled if p
        ):
            valid = False
        disputed = controlled != signed or not valid
        include = [f for f in lines.values() if f["party"] in active_set and f["party"]]
        # An unresolved borrower with no exhaustive bound prevents a definitive total.
        unplaced = False
        for f in lines.values():
            if f["party"]:
                continue
            options = identity.get(("borrowers", f["borrower"], "possible"))
            if not options or not options.isdisjoint(active_set):
                unplaced = True
                break
        for limit in limits:
            exposure = None
            if (
                valid
                and not unplaced
                and limit["basis"] == "commitment"
                and limit["currency"] == "USD"
            ):
                exposure = add(
                    None
                    if f["bank_share_minor"] is None
                    else amount(
                        f["bank_share_minor"] * 100,
                        rates.get(f["currency"], {}).get("rate"),
                    )
                    for f in include
                )
            excess, action = decide(limit, exposure, day)
            yield record(
                limit["decision_id"],
                [scope, *active_set],
                {
                    "members": sorted(p for p in active_set if p),
                    "signed": sorted(p for p in signed if p),
                    "controlled": sorted(p for p in controlled if p),
                    "lines": [f["facility"] for f in include],
                    "edges": [
                        e["edge"]
                        for e in data["edges"]
                        if e["holder"] in controlled
                        and e["investee"] in controlled
                        and active(e, day, cut)
                    ],
                    "unplaced": unplaced,
                },
                decision_id=limit["decision_id"],
                scope_id=scope,
                parent=subject,
                mode=mode,
                currency=limit["currency"],
                cap_minor=limit["cap"],
                observed_minor=exposure,
                excess_minor=excess,
                discrepancy=bool(disputed),
                escalation="Credit Risk review"
                if disputed or exposure is None
                else action,
                status=action,
            )


def view(plan, rt, progress):
    from .planner import Evaluation, boolean, finish
    from .runtime import readonly

    tic = monotonic()
    day, cut = plan.as_of, plan.known_at or plan.as_of
    src = plan.source
    name = plan.release
    audit = []
    graph = rt.graph(audit)
    needed = INPUTS[src]
    data = defaultdict(list)
    proof = {}
    closure = set()
    require(
        rt.meta.get("credit_catalog") == catalog.VERSION
        and name in rt.meta.get("credit_releases", []),
        "credit edition unavailable",
    )
    systems = SOURCE | catalog.SOURCE
    with (
        closing(readonly(rt.folder / (name + ".sqlite"))) as ix,
        Reader(name).open({systems[t] for t in needed}) as reader,
    ):
        manifest = reader.manifest
        require(
            digest(manifest) == rt.meta["releases"][name]["manifest"]
            and manifest["credit"] == catalog.VERSION,
            "inventory mismatch",
        )
        boundary = (
            date.fromisoformat(cut) + timedelta(days=1)
        ).isoformat() + "T00:00:00Z"
        require(
            all(
                manifest["watermarks"].get(s, "") >= boundary
                for s in set(catalog.SOURCE.values())
            ),
            "uncertified close",
        )
        identity = ids(ix, day, cut)
        parts = sorted(map(int, manifest["parts"]))
        for j, part in enumerate(parts):
            progress(j, len(parts))
            packet = reader.read_part(part, needed)
            for t, rows in packet.items():
                data[t].extend(rows)
            if src == "group_decisions":
                links = {
                    (d + ":" + i + ":" + v + ":" + u + ":" + r, k)
                    for d, i, k, v, u, r in ix.execute(
                        "select directory,local_id,kyc,valid_from,valid_until,recorded from decisions where packet=? and kyc!=''",
                        (part,),
                    )
                }
                closure.update(
                    graph.scope(name, part, direct(packet["edges"], day, cut), links)
                )
        audit.extend(reader.audit)
    for t in sorted(needed & catalog.PATHS.keys()):
        proof[t] = verify_paths(graph, name, t, data[t])
    data = rows_at(data, day, cut)

    def relationships():
        for table, versions in proof.items():
            for r in data[table]:
                key = r[catalog.FIELDS[table][0]]
                for col, target in versions[
                    (key, *(r[f] for f in catalog.TIME))
                ].items():
                    yield record(
                        key + ":" + col,
                        [key, target],
                        {table: [key]},
                        source=table,
                        record=key,
                        relationship=col,
                        target=table + "." + col,
                        target_id=target,
                        **{k: r[k] for k in catalog.TIME},
                    )

    if src == "credit_links":
        rows = relationships()
    elif src == "counterparty_risk":
        rows = portfolios(data, identity, day)
    else:
        lines, debts = positions(data, identity, day, cut, manifest)
        rows = {
            "credit_obligations": lambda: debts.values(),
            "facility_capacity": lambda: lines.values(),
            "group_decisions": lambda: groups(data, identity, day, cut, lines, closure),
            "protection": lambda: protection(data, debts, day),
        }[src]()
    selected = set(plan.subjects)
    ev = Evaluation(None)
    items = []
    unknown = missing = considered = 0
    for r in rows:
        if selected and selected.isdisjoint(r["_subjects"]):
            continue
        considered += 1
        decision = boolean(ev.value(plan.where, r))
        if decision is None:
            unknown += 1
        if not decision:
            continue
        values = {k: ev.value(v, r) for k, v in plan.select.items()}
        if any(v is None for v in values.values()):
            missing += 1
        values["_ref"] = ["all", src, r["_id"]]
        values["_evidence"] = dict(
            r["_evidence"], binding=[catalog.VERSION], cutoff=[cut]
        )
        values["_native"] = {
            label: r["currency"]
            for label, v in plan.select.items()
            if isinstance(v, str) and v.endswith("_minor") and r.get("currency")
        }
        items.append(values)
    final = finish(plan, items, None, unknown)
    progress(len(parts), len(parts))
    rt.check()
    summary = {
        "release": name,
        "as_of": day,
        "known_at": cut,
        "membership_at": day,
        "starting_rows": considered,
        "matched": len(items),
        "completion": "verified",
        "graph_version": rt.gid,
        "inventory_version": digest(manifest),
        "predicate_unknown": unknown,
        "rows_with_nulls": missing,
        "status": "partial" if missing or unknown else "complete" if items else "empty",
        "intent": plan.interpretation,
        "plan_id": digest(plan.model_dump()),
        "sources": sorted({x[0] for x in audit}),
        "seconds": round(monotonic() - tic, 3),
        "binding": catalog.VERSION,
    }
    return {"summary": summary, "rows": final, "audit": audit}
