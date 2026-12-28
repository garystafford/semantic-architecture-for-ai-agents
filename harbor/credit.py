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
    MONTHS,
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
    outstanding_cap,
    portfolio_result,
    recognize,
)
from .edition import POLICY as P
from .edition import (
    compute,
    explanation,
    filing_at,
    identity_at,
    outcome,
    prior_close,
    qualifies,
    required,
)
from .graph import direct
from .ledger import AccountEntries
from .native import Reader, root
from .semantics import evidence_ledger, ownership

INPUTS = {key: set(inputs) for key, inputs in catalog.BINDINGS["inputs"].items()}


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
    from .operational import contexts, instant, projected, selection

    snap = selection.get()
    graphs = [name]
    if snap:
        graphs.extend(
            uri
            for event in snap["events"]
            for key, uri, *_ in contexts(release, projected(event))
            if key == table
        )
    named = " ".join("<" + uri + ">" for uri in graphs)
    result = graph.run(f"""PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
        SELECT ?s ?r ?o WHERE {{
          VALUES (?r ?range) {{ {ranges} }}
          GRAPH <urn:hc16:ontology> {{
            ?r a <http://www.w3.org/2002/07/owl#ObjectProperty> ;
                rdfs:domain <{domain}> ; rdfs:range ?range .
          }}
          VALUES ?revision {{ {named} }} GRAPH ?revision {{?s ?r ?o}}
        }}""")
    if snap:
        # The version suffix is the source recording instant. The immutable
        # publication may also contain later values for another reporting date.
        result = [
            triple
            for triple in result
            if instant(unquote(triple[0].rsplit("/", 1)[1])) <= snap["cutoff"]
        ]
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
        if isinstance(rows, AccountEntries):
            result[name] = rows
            continue
        cols = catalog.FIELDS.get(name, FIELDS.get(name))
        key = catalog.BINDINGS["revisionKeys"].get(name, (cols[0],))
        if name == "edges":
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
    versions = defaultdict(list)
    for d, k, lo, hi, recorded, v, choices in ix.execute(
        "select directory,local_id,valid_from,valid_until,recorded,kyc,options from decisions"
    ):
        versions[d, k].append((lo, hi, recorded, v, choices))
    for (d, k), candidates in versions.items():
        selected = identity_at(candidates, day, cut)
        if selected:
            v, choices = selected[3:]
            result[d, k] = v or None
            result[d, k, "possible"] = set(json.loads(choices)) if not v else {v}
    return result


def record(key, subjects, evidence, **fields):
    return dict(
        fields, _id=key, _subjects=set(subjects) - {None, ""}, _evidence=evidence
    )


def positions(data, identity, day, cut, manifest, rules):
    """Reconcile accounts at their own grain. An unknown leg is never a zero."""
    totals = index([s for s in data["statements"] if s["close_day"] == day], "account")
    accts = index(data["accounts"], "account")
    postings = (
        data["postings"]
        if isinstance(data["postings"], AccountEntries)
        else group(data["postings"], "account")
    )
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
    liable = group(data["liabilities"], "obligation")
    co = group(data["co_borrowers"], "facility")
    names = {r["party"]: r["legal_name"] for r in data["parties"]}
    result, debts = {}, {}
    for line in data["lines"]:
        f = line["facility"]
        if f not in regs:
            continue
        party = identity.get(("borrowers", line["borrower_id"]))
        currency = line["currency"]
        locals_ = {line["borrower_id"]} | {b["borrower_id"] for b in co[f]}
        parties = {identity.get(("borrowers", k)) for k in locals_}
        joint = exactly_one({o["liability"] for o in obligations[f]})
        require(
            all(
                sum(x["share_bp"] for x in parts[f] if x["component"] == c) == 10000
                for c in (
                    rules["bankBasis"],
                    P["participation"]["funded"],
                    P["participation"]["standby"],
                )
            ),
            "unreconciled lender shares",
        )
        obs = obligations[f]
        amounts = []
        pools = {x["pool"] for x in obs}
        require(
            len(pools) <= P["rules"]["capacity"]["maxPools"],
            "multiple pools require an allocation rule",
        )
        for o in obs:
            oid = o["obligation"]
            require(
                {r["borrower_id"] for r in liable[oid]} == locals_
                and len(liable[oid]) == len(locals_)
                and all(x["basis"] == joint for x in liable[oid])
                and joint
                in [
                    P[k] if k in P else rules[k]
                    for k in P["rules"]["attribution"]["allowedRoles"]
                ]
                and (joint != P["sole"] or len(locals_) == 1),
                "inconsistent liability",
            )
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
                [f, oid, *parties, *locals_, *(a for a, *_ in legs)],
                {
                    "accounts": [a for a, *_ in legs],
                    "lines": [f],
                    "obligations": [oid],
                    "liabilities": [x["assignment"] for x in liable[oid]],
                    "participants": sorted(locals_),
                },
                obligation=oid,
                facility=f,
                borrower=o["borrower_id"],
                party=debtor,
                company=names.get(debtor),
                _parties=parties,
                co_borrowers=(
                    ", ".join(sorted(names[b] for b in parties - {debtor}))
                    if None not in parties
                    else None
                ),
                bank_principal_minor=bank_amounts(
                    balance, parts[f], P["participation"]["funded"], rules["bank"]
                )[0],
                creditor=o["creditor"],
                liability=o["liability"],
                currency=currency,
                principal_minor=balance,
                status=(
                    "verified"
                    if balance is not None and None not in parties
                    else "incomplete"
                ),
            )
        drawn = add(amounts) if obs else None
        limit = line["committed"]
        charges = uses[next(iter(pools))] if pools else []
        reserved, free, excess = capacity(
            limit, drawn, currency, charges, rules["reservedUse"]
        )
        share, retained = bank_amounts(
            limit, parts[f], rules["bankBasis"], rules["bank"]
        )
        result[f] = record(
            f,
            [*parties, *locals_, f, *[o["obligation"] for o in obs]],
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
            company=names.get(party),
            _parties=parties,
            _borrowers=locals_,
            syndicated=share is not None and share < limit,
            bank_drawn_minor=bank_amounts(
                drawn, parts[f], P["participation"]["funded"], rules["bank"]
            )[0],
            bank_reserved_minor=bank_amounts(
                reserved, parts[f], P["participation"]["standby"], rules["bank"]
            )[0],
            drawn_minor=drawn,
            reserved_minor=reserved,
            available_minor=free,
            excess_minor=excess,
            bank_share_minor=share,
            retained_minor=retained,
            status=(
                "verified"
                if None not in parties and None not in (free, share, retained)
                else "incomplete"
            ),
        )
    return result, debts


def security(data, debts, day, rules):
    """Allocate a single current value by contractual rank before filtering."""
    marks = group(data["appraisals"], "asset")
    opinions = group(data["opinions"], "agreement")
    collateral = group(data["pledges"], "pledge")
    posted = group(data["margin_state"], "asset")
    assigned = defaultdict(int)
    results = []
    require(rules["securityOrder"] == "senior-first", "unknown allocation method")
    for asset, claims in group(data["interests"], "asset").items():
        claims = sorted(
            claims,
            key=lambda r: r["priority"],
            reverse=P["protection"]["priority"] == "descending",
        )
        ids = {c["obligation"] for c in claims}
        value = exactly_one(v for v in marks[asset] if v["valued"] == day)
        if P["rules"]["collateral"]["priorityTie"] == "reject":
            require(
                len({c["priority"] for c in claims}) == len(claims),
                "ambiguous collateral priority",
            )
        amount_held = value["amount"] if value else None
        ccy = value["currency"] if value else None
        valid = required(
            "collateral",
            valuation=value,
            nonnegative=amount_held is not None and amount_held >= 0,
            noMargin=not posted[asset],
            distinctRanks=len({c["priority"] for c in claims}) == len(claims),
            distinctDebts=len(ids) == len(claims),
        )
        terms = []
        for c in claims:
            oid = c["obligation"]
            debt = debts.get(oid)
            opinion = exactly_one(opinions[c["interest"]])
            originals = collateral[c["pledge"]]
            if not (
                valid
                and debt
                and opinion
                and c["priority"] >= P["rules"]["collateral"]["minPriority"]
                and c["ceiling"] >= 0
                and c["pledge"] == value["pledge"]
                and c["pledgor"] == debt["borrower"]
                and debt["principal_minor"] is not None
                and originals
                and c["currency"] == ccy == debt["currency"]
                and all(x["currency"] == ccy for x in originals)
                and qualifies(
                    "legal",
                    opinion,
                    day=day,
                    component=rules["securityBasis"],
                    jurisdiction=P["jurisdiction"],
                )
                and 0
                <= opinion["haircut_bp"]
                <= P["rules"]["collateral"]["maxHaircutBP"]
            ):
                valid = False
                break
            terms.append(opinion)
        valid = valid and len({o["haircut_bp"] for o in terms}) == 1
        used = 0 if valid else None
        if valid:
            available = compute(
                "collateral",
                "haircut",
                value=amount_held,
                haircut=terms[0]["haircut_bp"],
            )
            for c, op in zip(claims, terms, strict=True):
                k = c["obligation"]
                if assigned[k] is None:
                    valid = False
                    break
                portion = (
                    compute(
                        "collateral",
                        "portion",
                        remaining=available - used,
                        ceiling=c["ceiling"],
                        uncovered=debts[k]["principal_minor"] - assigned[k],
                    )
                    if op["eligible"]
                    else 0
                )
                assigned[k] += portion
                used += portion
        if not valid:
            for k in ids:
                assigned[k] = None
            used = None
        parties = set().union(*(debts[k]["_parties"] for k in ids if k in debts))
        results.append(
            record(
                asset,
                [asset, *ids, *parties],
                {
                    "interests": [c["interest"] for c in claims],
                    "priority": [c["priority"] for c in claims],
                    "pledges": [c["pledge"] for c in claims],
                    "opinions": [o["opinion"] for o in terms],
                    "appraisal": [value["event"]] if value else [],
                    "margin": [m["netting"] for m in posted[asset]],
                },
                asset=asset,
                currency=ccy,
                valuation_minor=amount_held,
                claims=len(claims),
                obligations=", ".join(sorted(ids)),
                lending=True,
                trading=bool(posted[asset]),
                allocated_minor=used,
                status=(
                    "shared with Trading - withheld"
                    if posted[asset]
                    else "allocated" if valid else "review"
                ),
            )
        )
    return assigned, results


def contracts_at(data, rules):
    registry = index(data["parties"], "registration")
    caps = index(data["caps"], "cap_id")
    roles = group(data["roles_on_contract"], "agreement")
    issued = index(data["guarantee_register2"], "agreement")
    events = group(data["cap_events"], "cap_id")
    for cap_id, links in group(data["coverages"], "cap_id").items():
        g = exactly_one({r["agreement"] for r in links})
        cap = caps.get(cap_id)
        require(
            cap and g and g in issued and issued[g]["trigger"] == cap["trigger"],
            "missing guarantee or shared cap",
        )
        provider = exactly_one(
            r["participant"] for r in roles[g] if r["role"] == rules["providerRole"]
        )
        payee = exactly_one(
            r["participant"] for r in roles[g] if r["role"] == rules["beneficiaryRole"]
        )
        legal = registry.get(provider)
        evidence = {
            "agreement": [g],
            "registration": [issued[g]["event"]],
            "roles": [r["assignment"] for r in roles[g]],
            "cap": [cap_id],
            "events": [r["event"] for r in events[cap_id]],
            "coverage": [r["coverage"] for r in links],
        }
        balance = outstanding_cap(cap, events[cap_id])
        if payee != rules["bank"] or cap["direction"] != rules["inbound"] or not legal:
            balance = None
        yield g, cap, links, legal, payee, balance, evidence


def protection(data, debts, day, rules):
    assigned, assets = security(data, debts, day, rules)
    claims = group(data["interests"], "obligation")
    proofs = {a["asset"]: a["_evidence"] for a in assets}
    competing = group(data["coverages"], "obligation")
    policies = group(data["opinions"], "agreement")
    names = {p["party"]: p["legal_name"] for p in data["parties"]}
    for g, cap, links, provider, payee, balance, evidence in contracts_at(data, rules):
        ids = {r["obligation"] for r in links}
        obligations = [debts[k] for k in sorted(ids) if k in debts]
        parties = set().union(*(o["_parties"] for o in obligations))
        known = len(ids) == len(links) == len(obligations) and all(
            o["currency"] == cap["currency"] and o["creditor"] == payee
            for o in obligations
        )
        covered = add(o["principal_minor"] for o in obligations) if known else None
        collateral = add(assigned[k] for k in ids) if known else None
        contractual = recognized = residual = None
        opinion = exactly_one(policies[g])
        pid = provider["party"] if provider else None
        if (
            covered is not None
            and balance is not None
            and all(
                0 <= r["percent_bp"] <= 10000 and r["component"] == rules["component"]
                for r in links
            )
        ):
            eligible = {
                r["obligation"]: compute(
                    "protection",
                    "eligibleShare",
                    principal=debts[r["obligation"]]["principal_minor"],
                    percent_bp=r["percent_bp"],
                )
                for r in links
            }
            contractual = min(sum(eligible.values()), balance)
            if (
                collateral is not None
                and opinion
                and qualifies(
                    "legal",
                    opinion,
                    day=day,
                    component=rules["component"],
                    jurisdiction=P["jurisdiction"],
                )
                and None not in parties
                and pid not in parties
                and all(len(competing[k]) == 1 for k in ids)
                and len({r["priority"] for r in links}) == len(links)
            ):
                remaining = balance if opinion["eligible"] else 0
                allocations = {}
                for link in sorted(links, key=lambda x: x["priority"]):
                    k = link["obligation"]
                    portion, _ = recognize(
                        debts[k]["principal_minor"],
                        assigned[k],
                        min(eligible[k], remaining),
                    )
                    allocations[k] = portion
                    remaining -= portion
                recognized = sum(allocations.values())
                residual = covered - collateral - recognized
                evidence["guarantee_allocations_minor"] = allocations
        evidence.update(
            obligations=sorted(ids),
            provider=[pid],
            assets={c["asset"]: proofs[c["asset"]] for k in ids for c in claims[k]},
            approval=[opinion["opinion"]] if opinion else [],
            accounts=[a for o in obligations for a in o["_evidence"]["accounts"]],
        )
        yield record(
            cap["cap_id"],
            [
                g,
                cap["cap_id"],
                *ids,
                *parties,
                pid,
                *[o["facility"] for o in obligations],
            ],
            evidence,
            _provider=pid,
            agreement=g,
            provider=provider["legal_name"] if provider else None,
            beneficiary=payee,
            direction=cap["direction"],
            cap_id=cap["cap_id"],
            currency=cap["currency"],
            covered_minor=covered,
            remaining_minor=balance,
            contractual_minor=contractual,
            security_minor=collateral,
            recognized_minor=recognized,
            residual_minor=residual,
            obligations=len(ids),
            borrowers=(
                ", ".join(sorted(names[p] for p in parties))
                if parties and None not in parties
                else None
            ),
            status=(
                "incomplete"
                if contractual is None or None in parties
                else "contractual only" if recognized is None else "recognized"
            ),
        )


def network(data, identity, people, anc, day, cut, rules):
    from collections import deque

    filings = group(data["filings"], "party")
    liable = group(data["liabilities"], "obligation")
    paths = defaultdict(list)
    edges = []
    for g, cap, links, provider, _, balance, proof in contracts_at(data, rules):
        if not provider or balance is None:
            continue
        p = provider["party"]
        for link in links:
            for leg in liable[link["obligation"]]:
                b = identity.get(("borrowers", leg["borrower_id"]))
                if not b or (b == p and not P["rules"]["support"]["self"]):
                    continue
                paths[p].append((g, b))
                edges.append((p, b, g, link["obligation"], cap, balance, proof))
    for p, b, g, oid, cap, balance, proof in edges:
        queue = deque([(b, [g])])
        seen = {b}
        cycle = []
        while queue and not cycle:
            current, trace = queue.popleft()
            for agreement, target in sorted(paths[current]):
                if target == p:
                    cycle = trace + [agreement]
                    break
                if target not in seen:
                    seen.add(target)
                    queue.append((target, trace + [agreement]))
        filing = filing_at(filings[p], rules["location"])
        valid = not people[p]["ownership_issue"]
        parents = anc[p] if valid else set()
        yield record(
            g + ":" + oid + ":" + b,
            [g, p, b, oid, *parents],
            dict(
                proof,
                cycle=cycle,
                provider=[p],
                borrower=[b],
                filing=[filing["event"]] if filing else [],
                control=[
                    e["edge"]
                    for e in data["edges"]
                    if e["holder"] in parents
                    and e["investee"] in parents | {p}
                    and active(e, day, cut)
                    and all(e[k] == v for k, v in P["control"].items())
                ],
            ),
            agreement=g,
            provider=people[p]["legal_name"],
            provider_id=p,
            country=filing["code"] if filing else None,
            subsidiary=bool(parents) if valid else None,
            parent=people[p]["root_name"],
            borrower=people[b]["legal_name"],
            borrower_id=b,
            obligation=oid,
            currency=cap["currency"],
            remaining_minor=balance,
            trigger=cap["trigger"],
            cycle=bool(cycle),
            status="confirmed cycle" if cycle else "direct support",
        )


def required_run(valid, run):
    gates = {"offset": valid, "run": run is not None}
    return all(gates[k] for k in P["rules"]["coverage"]["eligibility"])


def portfolios(data, identity, day, rules):
    terms = group(data["trade_terms"], "netting")
    traders = index(data["trades"], "trade")
    registered = {
        r["instrument"] for r in data["trade_register"] if status(r, day) == "active"
    }
    require(
        registered
        == {t["trade"] for t in data["trade_terms"] if t["trade"] in registered}
        and registered <= traders.keys(),
        "incomplete netting population",
    )
    values = group(data["fair_values"], "trade")
    opinions = group(data["opinions"], "agreement")
    margins = group(data["margin_state"], "netting")
    results = group(data["risk_runs"], "netting")
    require(
        len(registered) == sum(r["trade"] in registered for r in data["trade_terms"]),
        "multiple active sets for one trade",
    )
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
        margin = exactly_one(margins[net])
        valid, run = (
            portfolio_result(
                members,
                margin,
                marks,
                exactly_one(opinions[net]),
                results[net],
                day,
                rules,
            )
            if party
            else (False, None)
        )
        replaced = {
            r["replaces"]
            for r in results[net]
            if r["decision"] in P["derivatives"]["replaces"]
        }
        approved = [
            r["run"]
            for r in results[net]
            if r["decision"] == P["derivatives"]["decision"]
            and r["run"] not in replaced
        ]
        positive = sum(compute("netting", "positive", mark=v) for v in obs)
        netted = compute("netting", "net", signed=sum(obs)) if valid else None
        yield record(
            net,
            [party, net, *live],
            {
                "trades": sorted(live),
                "marks": [m["event"] for m in marks if m],
                "margin": [margin["event"]] if margin else [],
                "netting": [net],
                "opinions": [o["opinion"] for o in opinions[net]],
                "runs": [run["run"]] if run else [],
                "approved_runs": approved,
            },
            netting=net,
            master=exactly_one({m["master"] for m in members}),
            counterparty=party,
            company=next(
                (p["legal_name"] for p in data["parties"] if p["party"] == party), None
            ),
            netted_minor=netted,
            offset_minor=(
                compute("netting", "offset", positive=positive, netted=netted)
                if valid
                else None
            ),
            variation_minor=margin["variation"] if margin else None,
            currency=currency,
            trade_count=len(live),
            positive_minor=positive if len(obs) == len(live) else None,
            signed_minor=sum(obs) if len(obs) == len(live) else None,
            future_minor=run["amount"] if run else None,
            horizon=run["horizon"] if run else None,
            confidence=run["confidence"] if run else None,
            model=run["model"] if run else None,
            reportable=required_run(valid, run),
            offset_verified=valid,
            status=outcome(offset=valid, run=run is not None),
        )


def dependencies(data, identity, people, day, rules):
    approved = defaultdict(set)
    for r in data["perimeters"]:
        if (
            r["mode"] == rules["connectedRule"]
            and r["authority"]
            and qualifies("membership", r, day=day, decision=P["limit"]["decision"])
        ):
            approved[r["scope_id"]].add(identity.get(("subjects", r["member_id"])))
    for d in data["dependencies"]:
        a, b = d["dependent"], d["supplier"]
        if a not in people or b not in people:
            continue
        scopes = [
            s
            for s, m in approved.items()
            if (
                {a, b} == m
                if P["rules"]["dependency"]["connection"] == "exact pair"
                else {a, b} <= m
            )
            and None not in m
        ]
        roots = (people[a]["root"], people[b]["root"])
        reliable = (
            0 <= d["numerator"] <= d["denominator"]
            and d["denominator"] >= P["rules"]["dependency"]["minDenominator"]
        )
        yield record(
            d["event"],
            [a, b],
            {"dependencies": [d["event"]], "approvals": scopes},
            dependent=people[a]["legal_name"],
            supplier=people[b]["legal_name"],
            basis=d["basis"],
            numerator=d["numerator"],
            denominator=d["denominator"],
            concentration_pct=(
                compute(
                    "dependency",
                    "percentage",
                    numerator=d["numerator"],
                    denominator=d["denominator"],
                )
                if reliable
                else None
            ),
            replaceable=bool(d["replaceable"]),
            common_control=roots[0] == roots[1] if None not in roots else None,
            connected=bool(scopes),
            status="approved connection" if scopes else "observed only",
        )


def parent_chain_valid(limit, limits):
    seen = set()
    parent = limit["parent_limit"]
    while parent:
        if parent in seen or parent not in limits:
            return False
        seen.add(parent)
        parent = limits[parent]["parent_limit"]
    return True


def groups(
    data,
    identity,
    day,
    cut,
    lines,
    people,
    desc,
    prior,
    previous,
    rules,
    prior_invalid=frozenset(),
):
    lists = group(data["perimeters"], "scope_id")
    rates = index(
        [
            r
            for r in data["fx"]
            if r["valued"] == day
            and r["quote"] == P["currency"]["quote"]
            and r["rate_type"] == P["currency"]["rate"]
        ],
        "currency",
    )
    require(
        all(r["rate"] > 0 for r in rates.values())
        and rates.get(P["currency"]["quote"], {}).get(
            "rate", P["rules"]["fx"]["quotePerUnit"]
        )
        == P["rules"]["fx"]["quotePerUnit"],
        "invalid close rate",
    )

    def exposure(members, field):
        selected = []
        for f in lines.values():
            if not members.isdisjoint(f["_parties"] - {None}):
                selected.append(f)
            elif None in f["_parties"]:
                for b in f["_borrowers"]:
                    if not identity.get(("borrowers", b)):
                        options = identity.get(("borrowers", b, "possible"))
                        if (
                            P["rules"]["limits"]["missingBorrower"] == "all"
                            or not options
                            or not options.isdisjoint(members)
                        ):
                            return None, []
        value = add(
            (
                amount(
                    f[field] * P["rules"]["fx"]["minorPerMajor"],
                    rates.get(f["currency"], {}).get("rate"),
                )
                if f[field] is not None
                else None
            )
            for f in selected
        )
        return value, sorted(f["facility"] for f in selected)

    limits = index(data["credit_limits"], "decision_id")
    for limit in limits.values():
        scope = limit["scope_id"]
        members = lists[scope]
        subject = exactly_one(
            {identity.get(("subjects", m["subject_id"])) for m in members}
        )
        mode = exactly_one({m["mode"] for m in members})
        signed = {identity.get(("subjects", m["member_id"])) for m in members}
        controlled = (
            {subject} if P["rules"]["control"]["includeAnchor"] else set()
        ) | desc.get(subject, set())
        follows = P["limit"]["membership"].get(mode) == "descendants"
        active_set = controlled if follows else signed
        valid = (
            subject in people
            and mode in P["limit"]["membership"]
            and None not in active_set
            and active_set <= people.keys()
            and limit["basis"] in P["limit"]["basis"]
            and limit["currency"] == P["currency"]["quote"]
            and parent_chain_valid(limit, limits)
            and all(
                m["authority"]
                and qualifies("membership", m, day=day, decision=P["limit"]["decision"])
                for m in members
            )
        )
        if follows and any(
            k not in people or people[k]["ownership_issue"] for k in controlled
        ):
            valid = False
        field = P["limit"]["basis"].get(limit["basis"])
        observed, facilities = exposure(active_set, field) if valid else (None, [])
        prior_total = None
        if valid and previous and follows:
            before = {subject} | {b for a, b in prior if a == subject}
            if before.isdisjoint(prior_invalid):
                prior_total, _ = exposure(before, field)
        delta = compute("limits", "change", observed=observed, prior=prior_total)
        disputed = controlled != signed or not valid
        excess, action = decide(limit, observed, day)
        yield record(
            limit["decision_id"],
            [scope, *active_set],
            {
                "members": sorted(active_set - {None}),
                "signed": sorted(signed - {None}),
                "controlled": sorted(controlled - {None}),
                "lines": facilities,
                "limit": [limit["decision_id"]],
                "prior_close": previous,
                "membership": [m["membership"] for m in members],
                "edges": [
                    e["edge"]
                    for e in data["edges"]
                    if e["holder"] in controlled
                    and e["investee"] in controlled
                    and active(e, day, cut)
                    and all(e[k] == v for k, v in P["control"].items())
                ],
            },
            decision_id=limit["decision_id"],
            scope_id=scope,
            parent=subject,
            company=people.get(subject, {}).get("legal_name"),
            mode=mode,
            parent_limit=limit["parent_limit"],
            members=len(active_set) if valid else None,
            currency=limit["currency"],
            basis=limit["basis"],
            cap_minor=limit["cap"],
            observed_minor=observed,
            excess_minor=excess,
            headroom_minor=compute(
                "limits", "headroom", cap=limit["cap"], observed=observed
            ),
            prior_members_minor=prior_total,
            membership_effect_minor=delta,
            discrepancy=bool(disputed),
            escalation=(
                P["limit"]["escalate"]
                if (disputed and P["rules"]["limits"]["escalateOnDisagreement"])
                or observed is None
                or action == P["limit"]["states"]["uncertain"]
                else action
            ),
            status=action,
        )


def view(plan, rt, progress):
    from contextlib import ExitStack

    with ExitStack() as files:
        return evaluate_credit(plan, rt, progress, files)


def evaluate_credit(plan, rt, progress, files):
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
    prior = set()
    previous = prior_close(day, MONTHS)
    rules = catalog.read_policy(graph)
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
            (manifest.get("generation") or digest(manifest))
            == rt.meta["releases"][name]["manifest"]
            and manifest["credit"] == catalog.INVENTORY,
            "inventory mismatch",
        )
        boundary = (
            date.fromisoformat(cut) + timedelta(days=1)
        ).isoformat() + "T00:00:00Z"
        require(
            all(
                manifest["watermarks"].get(s, "") >= boundary
                for s in {systems[t] for t in needed}
            ),
            "uncertified close",
        )
        identity = ids(ix, day, cut)
        if manifest.get("operational") and "postings" in needed:
            data["postings"] = files.enter_context(
                closing(AccountEntries(root(), day, cut))
            )
        parts = list(reader.covers())
        for j, part in enumerate(parts):
            progress(j, len(parts))
            for partition in reader.covers()[part]:
                for t in sorted(needed):
                    data[t].extend(reader.read_part(partition, [t])[t])
            packet = data
            if "edges" in needed:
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
                if src == "group_decisions" and previous:
                    prior.update(
                        graph.scope(
                            name, part, direct(packet["edges"], previous, cut), links
                        )
                    )
        audit.extend(reader.audit)
    for t in sorted(needed & catalog.PATHS.keys()):
        proof[t] = verify_paths(graph, name, t, data[t])
    prior_invalid = set()
    if previous and src == "group_decisions":
        old = index(effective(data["parties"], previous, cut, ("party",)), "party")
        ownership(
            old,
            data["edges"],
            data["declarations"],
            direct(data["edges"], previous, cut),
            prior,
            previous,
            cut,
        )
        prior_invalid = {k for k, p in old.items() if p["ownership_issue"]} | {
            p["party"] for p in data["parties"] if p["party"] not in old
        }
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

    if "edges" in needed:
        people = index(data["parties"], "party")
        _, desc, anc = ownership(
            people,
            data["edges"],
            data["declarations"],
            direct(data["edges"], day, cut),
            closure,
            day,
            cut,
        )
    if src == "business_dependencies":
        rows = dependencies(data, identity, people, day, rules)
    elif src == "guarantee_network":
        rows = network(data, identity, people, anc, day, cut, rules)
    elif src == "credit_links":
        rows = relationships()
    elif src == "counterparty_risk":
        rows = portfolios(data, identity, day, rules)
    else:
        lines, debts = positions(data, identity, day, cut, manifest, rules)
        rows = {
            "credit_obligations": lambda: debts.values(),
            "facility_capacity": lambda: lines.values(),
            "group_decisions": lambda: groups(
                data,
                identity,
                day,
                cut,
                lines,
                people,
                desc,
                prior,
                previous,
                rules,
                prior_invalid,
            ),
            "protection": lambda: protection(data, debts, day, rules),
            "asset_claims": lambda: security(data, debts, day, rules)[1],
        }[src]()
    selected = set(plan.subjects)
    ev = Evaluation(None)
    items = []
    unknown = missing = considered = 0
    coverage = {}
    if src == "counterparty_risk" and not selected:
        rows = list(rows)
        criteria = P["rules"]["coverage"]
        population = len({r[criteria["denominator"]] for r in rows})
        require(population == len(rows), "duplicate netting set")
        reportable = sum(all(r[k] for k in criteria["numerator"]) for r in rows)
        unverified = sum(not r[criteria["verifiedField"]] for r in rows)
        coverage = {
            "population": population,
            "approved": sum(
                len(r["_evidence"][criteria["approvedField"]]) for r in rows
            ),
            "approved_without_offset": sum(
                bool(r["_evidence"][criteria["approvedField"]])
                and not r[criteria["verifiedField"]]
                for r in rows
            ),
            "reportable": reportable,
            "unverified": unverified,
            "unavailable": population - reportable - unverified,
            "coverage_pct": compute(
                "coverage", "coveragePct", eligible=reportable, population=population
            ),
        }
    for r in rows:
        if plan.subject_scope == "provider" and r["_provider"] not in selected:
            continue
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
            if isinstance(v, str)
            and v.removeprefix("$") in catalog.BINDINGS["units"]["native"]
            and r.get("currency")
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
        "inventory_version": (manifest.get("generation") or digest(manifest)),
        "predicate_unknown": unknown,
        "rows_with_nulls": missing,
        "status": "partial" if missing or unknown else "complete" if items else "empty",
        "intent": plan.interpretation,
        "plan_id": digest(plan.model_dump()),
        "sources": sorted({x[0] for x in audit}),
        "seconds": round(monotonic() - tic, 3),
        "binding": catalog.VERSION,
        "policy": rules,
        "definition": explanation(src, day, cut),
        "applied_measures": {
            key: [src]
            for key in plan.select.keys() | plan.measures.keys() | plan.derive.keys()
        },
        "result_type": "policy measure",
        "portfolio": coverage,
    }
    return {"summary": summary, "rows": final, "audit": audit}


def joint_claims(data, rules):
    claims = group(data["liabilities"], "obligation")
    verified = set()
    for facility, obligations in group(data["obligations"], "facility").items():
        joint = None
        for o in obligations:
            legs = claims[o["obligation"]]
            borrowers = {leg["borrower_id"] for leg in legs}
            require(
                len(borrowers) == len(legs)
                and o["borrower_id"] in borrowers
                and all(leg["basis"] == o["liability"] for leg in legs),
                "unreconciled borrower assignments",
            )
            if o["liability"] == rules["jointBasis"]:
                others = borrowers - {o["borrower_id"]}
                require(
                    others and (joint is None or joint == others),
                    "conflicting joint assignments",
                )
                joint = others
            else:
                require(
                    o["liability"] == P["sole"] and len(legs) == 1,
                    "missing liability shares",
                )
        if joint:
            require(
                all(o["liability"] == rules["jointBasis"] for o in obligations),
                "mixed facility liability",
            )
            verified.update((facility, k) for k in joint)
    return verified
