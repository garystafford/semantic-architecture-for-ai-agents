"""Materialize one authorized, verified covering partition in request memory."""

import json
from collections import Counter, defaultdict
from datetime import date
from fractions import Fraction
from itertools import chain

from .contract import (
    DIRS,
    FIELDS,
    GRADES,
    MONTHS,
    OPEN,
    START,
    active,
    amount,
    effective,
    group,
    require,
    status,
)
from .edition import (
    BINDINGS,
    compute,
    filing_at,
    identity_at,
    percent,
    prior_close,
    within,
)
from .edition import current as P
from .graph import direct


def unique(values):
    return list({r["_key"]: r for r in values}.values())


def by_currency(lines):
    out = defaultdict(list)
    for f in lines:
        if f["joint_owner"]:
            out[f["joint_owner"], f["currency"]].append(f)
    return out


def exchange(rates, ccy, minor):
    return amount(minor, rates.get(ccy))


def distribute(facility, legs, weights):
    drawn = Counter()
    for a in legs:
        drawn[a["branch"]] += a["drawn_usd"]
    w = {r["branch"]: r["weight_bp"] for r in weights}
    permitted = bool(weights) and all(r["authority"] for r in weights)
    if permitted:
        require(
            set(w) == set(drawn)
            and len(w) == len(weights)
            and min(w.values()) >= 0
            and sum(w.values()) == 10000,
            "invalid branch weights",
        )
        bases = {k: facility["undrawn_usd"] * v for k, v in w.items()}
        allocations = {k: n // 10000 for k, n in bases.items()}
        for k in sorted(
            sorted(w, reverse=P["rules"]["allocation"]["branchTie"] == "descending"),
            key=lambda k: -(bases[k] % 10000),
        )[: facility["undrawn_usd"] - sum(allocations.values())]:
            allocations[k] += 1
    return [
        {
            "branch": k,
            "drawn_usd": v,
            "allocated_usd": (
                compute(
                    "balances", "branchContribution", drawn=v, allocated=allocations[k]
                )
                if permitted
                else None
            ),
            "weight_bp": w.get(k) if permitted else None,
        }
        for k, v in drawn.items()
    ]


def grade(reviews, uncertain, day, cut, kind):
    spec = P["rules"]["review"]

    def eligible(row):
        return row[spec["dateField"]] <= day and row[spec["knownField"]][:10] <= cut

    def priority(row):
        return tuple(row[key] for key in spec["priority"])

    rows = [r for r in reviews if eligible(r)]
    replaced = {r[spec["supersedes"]] for r in rows}
    current = [r for r in rows if r[spec["revisionKey"]] not in replaced]
    best = max(map(priority, current), default=())
    chosen = [r for r in current if priority(r) == best]
    if any(
        eligible(r)
        and r[spec["revisionKey"]] not in replaced
        and (
            priority(r) >= best
            or r[spec["supersedes"]] in {v[spec["revisionKey"]] for v in chosen}
        )
        for r in uncertain
    ):
        return None, "unresolved subject"
    if not chosen:
        return None, "missing review"
    if len(chosen) != 1:
        require(spec["ties"] == "withhold", "ambiguous rating review")
        return None, "tied reviews"
    r = chosen[0]
    latest = r[spec["dateField"]]
    rating = P["rating"]
    if r["state"] != rating["state"]:
        return None, spec["withdrawalReason"]
    if r["scale"] != rating["scales"].get(kind) or r["grade"] not in (
        rating["personal"] if kind == "person" else GRADES
    ):
        return None, "unknown scale"
    if not within(
        (date.fromisoformat(day) - date.fromisoformat(latest)).days,
        rating["days"],
        P["rules"]["review"]["maxAgeEnd"],
    ):
        return None, "stale"
    return r["grade"], None


def policy(rows, scope, day, cut):
    entries = [
        v
        for v in rows
        if v["scope"] == scope
        and v["basis"] == P["limit"]["gross"]
        and v["currency"] == P["currency"]["quote"]
        and active(v, day, cut)
    ]
    replaced = {
        v["replaces"] for v in entries if v["decision"] in P["limit"]["replaces"]
    }
    usable = [
        r
        for r in entries
        if r["policy"] not in replaced
        and r["decision"] == P["limit"]["decision"]
        and r["authority"]
        and r["cap"] >= P["rules"]["limits"]["generalMinimum"]
    ]
    return usable[0]["cap"] if len(usable) == 1 else None


def ownership(people, edges, disclosures, pairs, closure, day, cut):
    incoming = defaultdict(set)
    children = defaultdict(set)
    ancestors = defaultdict(set)
    descendants = defaultdict(set)
    for a, b in pairs:
        incoming[b].add(a)
        children[a].add(b)
    for a, b in closure:
        ancestors[b].add(a)
        descendants[a].add(b)
    require(set(pairs) <= closure, "incomplete Jena inference")
    for a, b in closure:
        require(
            a in people
            and b in people
            and (b in children[a] or children[a] & ancestors[b]),
            "unsupported control",
        )
        require(children[b] <= descendants[a], "incomplete transitive closure")
    declarations = group(effective(disclosures, day, cut, ("party",)), "party")
    recorded = group([e for e in edges if e["recorded"][:10] <= cut], "investee")
    issues = defaultdict(set)
    for k in people:
        decls = declarations[k]
        if "cycle" in P["rules"]["control"]["deny"] and k in ancestors[k]:
            issues[k].add(P["rules"]["control"]["issues"][0])
        if len(decls) != 1 or decls[0]["declared"] not in P["declarations"]:
            issues[k].add(P["rules"]["control"]["issues"][1])
        else:
            decl = decls[0]
            actual = {e["edge"] for e in recorded[k]}
            listed = set(filter(None, decl["edges"].split(",")))
            if listed != actual or (
                decl["declared"] == P["rules"]["control"]["emptyDeclaration"]
                and (incoming[k] or actual)
            ):
                issues[k].add("incomplete control declaration")
    for e in edges:
        if (
            "disputed" in P["rules"]["control"]["deny"]
            and e["disputed"]
            and active(e, day, cut)
        ):
            issues[e["investee"]].add("disputed control")
    roots = {}
    for k in people:
        chain_ = ancestors[k] | {k}
        possible = {x for x in chain_ if not incoming[x]}
        scope = (
            chain_
            if P["rules"]["control"]["propagate"] == "ancestors"
            else chain_ | set().union(*(descendants[x] for x in chain_))
        )
        reasons = {reason for x in scope for reason in issues.get(x, ())}
        if "multiple" in P["rules"]["control"]["deny"] and len(possible) > 1:
            reasons.add("multiple ultimate controllers")
        if not possible and not reasons:
            reasons.add("no confirmed ultimate controller")
        people[k]["ownership_issue"] = ", ".join(sorted(reasons)) or None
        roots[k] = next(iter(possible)) if not reasons else None
    for k, p in people.items():
        p.update(
            root=roots[k],
            root_name=people[roots[k]]["legal_name"] if roots[k] else None,
            is_root=roots[k] == k,
            child_count=len(children[k]),
            descendant_count=len(descendants[k]),
            standalone=roots[k] == k and not descendants[k],
        )
    return children, descendants, ancestors


def evidence_ledger(account, statement, events, day, cut, complete, admit=True):
    rows = sorted(
        (
            e
            for e in events
            if e[P["rules"]["ledger"]["cutoff"]][:10] <= day
            and e["recorded"][:10] <= cut
        ),
        key=lambda e: e["seq"],
    )
    reconstructed = None
    if complete and account.get("opening") is not None:
        require(
            all(
                e["seq"] == j and e["currency"] == account["currency"]
                for j, e in enumerate(rows, P["rules"]["ledger"]["sequenceStart"])
            ),
            "incomplete sequence",
        )
        reconstructed = account["opening"] + sum(e["delta"] for e in rows)
    if statement and P["rules"]["ledger"]["firstSource"] == "statement":
        if reconstructed is not None:
            require(
                statement["balance"] == reconstructed
                and statement["entries"] == len(rows),
                "statement conflict",
            )
        if reconstructed is None and P["rules"]["ledger"]["requireReconciliation"]:
            return statement["balance"], None, "unreconciled"
        return statement["balance"], statement["balance"], "statement"
    return (
        reconstructed,
        reconstructed if admit and P["rules"]["ledger"]["reconstruction"] else None,
        "reconstructed" if reconstructed is not None else "missing",
    )


class World:
    def __init__(
        self,
        data,
        ix,
        graph,
        release,
        packet,
        day,
        cut,
        fx,
        ref,
        from_day=None,
        ownership_day=None,
        ledger=False,
        admit=True,
        date_basis="booking",
        flows=False,
        coverage=(),
        trace_history=False,
    ):
        def in_window(ev):
            when = ev["value_day"] if date_basis == "value" else ev["booked"][:10]
            return (from_day or START) <= when <= day and ev["recorded"][:10] <= cut

        self.data = data
        self.day = day
        self.cut = cut
        self.packet = packet
        fx_rows = [
            r
            for r in data.get("fx", [])
            if r["recorded"][:10] <= cut and r["valued"] <= day
        ]
        rate_history = {(r["currency"], r["valued"]): r["rate"] for r in fx_rows}
        self.rows = defaultdict(list)
        self.links = defaultdict(lambda: defaultdict(list))
        self.options = {}
        self.unknown = defaultdict(set)
        self.byid = {}
        self.ledger = ledger
        self.paths = defaultdict(list)

        def add(kind, r, key, owner=None):
            r["_key"] = (kind, key)
            self.rows[kind].append(r)
            self.byid[kind, key] = r
            if owner:
                self.attach(owner, r)
            return r

        people = {
            r["party"]: add("parties", r, r["party"])
            for r in data["parties"]
            if active(r, ownership_day or day, cut)
        }
        self.people = people
        local = {}
        raw_links = set()
        decisions = defaultdict(list)
        for d, i, state, k, choices, miss, start, end, recorded in ix.execute(
            "SELECT directory,local_id,status,kyc,options,may_miss,valid_from,valid_until,recorded FROM decisions WHERE packet=?",
            (packet,),
        ):
            if k:
                raw_links.add(
                    (d + ":" + i + ":" + start + ":" + end + ":" + recorded, k)
                )
            if recorded[:10] > cut:
                continue
            decisions[d, i].append((start, end, recorded, k))
            if not k:
                possible = set(json.loads(choices)) if choices != "[]" else set(people)
                self.options[d, i, start, recorded] = tuple(sorted(possible)) + (
                    (None,) if miss else ()
                )

        def identity(d, i, asof):
            selection = identity_at(decisions[d, i], asof, cut)
            if selection is None:
                return None, None
            start, _, recorded, k = selection
            return k or None, (d, i, start, recorded)

        for d, i in decisions:
            local[d, i] = identity(d, i, day)[0]
        for d in DIRS.values():
            for r in effective(data[d], day, cut, (FIELDS[d][0],)):
                i = r[FIELDS[d][0]]
                k = local[d, i]
                out = {
                    f: v
                    for f, v in r.items()
                    if f
                    not in (
                        "bounds",
                        "authority",
                        "may_miss",
                        "tax_no",
                        "fiscal_code",
                        "tax_ref",
                        "tax_id",
                    )
                }
                out.update(owner=k, identity="matched" if k else "unresolved")
                add(d, out, i, k)
        ownerday = ownership_day or day
        pairs = direct(data["edges"], ownerday, cut)
        closure = graph.scope(release, packet, pairs, raw_links)
        children, desc, anc = ownership(
            people, data["edges"], data["declarations"], pairs, closure, ownerday, cut
        )
        previous_members = {}
        if data.get("compare_members") and (prior := prior_close(ownerday, MONTHS)):
            old_people = {
                r["party"]: dict(r) for r in data["parties"] if active(r, prior, cut)
            }
            old_pairs = direct(data["edges"], prior, cut)
            old_closure = graph.scope(release, packet, old_pairs, raw_links)
            _, old_desc, _ = ownership(
                old_people,
                data["edges"],
                data["declarations"],
                old_pairs,
                old_closure,
                prior,
                cut,
            )
            previous_members = {
                k: old_desc[k] | {k}
                for k in old_people
                if all(old_people[t]["root"] for t in old_desc[k] | {k})
            }
        self.desc = desc
        self.anc = anc
        self.children = children
        self.quarantine = {k for k, p in people.items() if not p["root"]}
        for k, person in people.items():
            for rel, ids in [
                ("children", children[k]),
                ("descendants", desc[k]),
                ("ancestors", anc[k]),
                ("members", desc[k] | {k}),
            ]:
                self.links["parties", k][rel] = [people[i] for i in sorted(ids)]
            for rel in ["children", "descendants", "members", "ancestors"]:
                candidates = self.links["parties", k][rel]
                if (
                    any(z["party"] in self.quarantine for z in candidates)
                    or k in self.quarantine
                ):
                    self.links["parties", k][rel] = [
                        z for z in candidates if z["party"] not in self.quarantine
                    ]
                    person.setdefault("_uncertain_relations", set()).add(rel)
            if k in self.quarantine or desc[k] & self.quarantine:
                person.update(descendant_count=None, standalone=None)
                if k in self.quarantine or children[k] & self.quarantine:
                    person["child_count"] = None
            person["control_path"] = None
            if person["root"]:
                path = [k]
                while path[-1] != person["root"]:
                    parents = [x for x in anc[path[-1]] if path[-1] in children[x]]
                    if len(parents) != 1 or parents[0] in path:
                        break
                    path.append(parents[0])
                if path[-1] == person["root"]:
                    person["control_path"] = " → ".join(
                        people[x]["legal_name"] for x in path
                    )
                self.links["parties", k]["parent_group"] = [people[person["root"]]]
        for r in data["edges"]:
            if active(r, ownerday, cut):
                add("edges", r, r["edge"], r["investee"])
                self.links["parties", r["holder"]]["outgoing"].append(r)
        for t in ["declarations", "filings", "roles"]:
            for r in (
                effective(data[t], day, cut, ("party",))
                if t == "declarations"
                else data[t]
            ):
                if active(r, day, cut) and r["party"] in people:
                    add(t, r, r["event"], r["party"])

        def owned(t, r, key, d, i, when=None):
            k, choice = identity(d, i, when or day)
            if choice is None:
                choice = (d, i, "", when or day)
                self.options[choice] = tuple(people) + (None,)
            r["owner"] = k
            if not k:
                r["_choice"] = choice
                for x in self.options[choice]:
                    if x:
                        self.unknown[x, t].add(r.get("_key", (t, key)))
            add(t, r, key, k)
            self.links[d, i][t].append(r)
            return k

        for t, key in [("ratings", "review"), ("limits", "policy")]:
            for r in data[t]:
                if (
                    r["recorded"][:10] <= cut
                    and r.get("effective", r.get("valid_from")) <= day
                    and ("subjects", r["subject_id"]) in local
                ):
                    owned(t, r, r[key], "subjects", r["subject_id"])
        for k, p in people.items():
            links = self.links["parties", k]
            filings = links["filings"]
            for role, output in P["location"].items():
                chosen = filing_at(filings, role)
                p[output] = chosen["code"] if chosen else None
            p["sites"] = sorted(
                {
                    r["code"]
                    for r in filings
                    if r["role"] == P["rules"]["review"]["siteRole"] and r["approved"]
                }
            )
            p["grade"], p["grade_issue"] = grade(
                links["ratings"],
                [self.byid[x] for x in self.unknown[k, "ratings"]],
                day,
                cut,
                p["kind"],
            )
            p.update(
                band=ref["band"].get(p["grade"]),
                region=ref["region"].get(p["country"]),
                section=ref["section"].get(p["activity"]),
            )
            p["grade_order"] = (
                GRADES.index(p["grade"]) if p["grade"] in GRADES else None
            )
            p["name"] = p["legal_name"]
            p.pop("tax_id", None)
        regs = {}
        for t in ("account", "facility", "guarantee", "trade"):
            regs[t] = {}
            for r in effective(data[t + "_register"], day, cut, ("instrument",)):
                r["status"] = status(r, day)
                add(t + "_register", r, r["instrument"])
                if r["status"] == "active":
                    regs[t][r["instrument"]] = r
        statements = effective(data["statements"], day, cut, ("account", "close_day"))
        st = {r["account"]: r for r in statements if r["close_day"] == day}
        histories = group(statements, "account")
        from .ledger import AccountEntries

        scoped = isinstance(data.get("postings"), AccountEntries)
        events = (
            data["postings"]
            if scoped
            else group(
                effective(data.get("postings", []), day, cut, ("account", "seq")),
                "account",
            )
        )
        all_holders = group(data["holders"], "account")

        def owners(a, when):
            return {
                k
                for h in all_holders[a]
                if h["role"] == P["rules"]["attribution"]["holderRole"]
                and active(h, when, cut)
                if (k := identity("customers", h["cif"], when)[0])
            }

        for a in data["accounts"]:
            i = a["account"]
            for observation in histories[i]:
                when = observation["close_day"]
                if not (from_day or START) <= when <= day:
                    continue
                observation["currency"] = a["currency"]
                owned("statements", observation, (i, when), "customers", a["cif"], when)
                observation["_holders"] = owners(i, when)
                self.links["accounts", i]["statements"].append(observation)
            if ledger and not scoped:
                for ev in events[i]:
                    if not in_window(ev):
                        continue
                    when = ev["booked"][:10]
                    ev["_cif"] = a["cif"]
                    k = owned(
                        "postings", ev, (i, ev["seq"]), "customers", a["cif"], when
                    )
                    ev["_holders"] = owners(i, when)
                    self.links["accounts", i]["postings"].append(ev)
                    for other in ev["_holders"] - {k}:
                        self.attach(other, ev)
        branches = group(
            [r for r in data["branches"] if active(r, day, cut)], "account"
        )
        holder = group([r for r in data["holders"] if active(r, day, cut)], "account")
        accounts = defaultdict(list)
        for a in data["accounts"]:
            i = a["account"]
            if i not in regs["account"]:
                continue
            require(len(branches[i]) == 1, "branch coverage")
            a["branch"] = branches[i][0]["branch"]
            watermark = st.get(i)
            # Require independent evidence of the endpoint sequence as well as a verified read.
            account_events = events[i]
            complete = ledger and (watermark is not None or i in coverage)
            if ledger and i in coverage:
                require(
                    coverage[i]
                    == len([x for x in account_events if x["booked"][:10] <= day]),
                    "incomplete ledger watermark",
                )
            a["balance"], a["_cert"], a["basis"] = evidence_ledger(
                a, watermark, account_events, day, cut, complete, admit
            )
            a["overdraft"] = (
                compute("ledger", "overdraft", balance=a["balance"]) > 0
                if a["balance"] is not None
                and a["product"] == P["rules"]["ledger"]["depositProduct"]
                else None
            )
            a["balance_usd"] = exchange(fx, a["currency"], a["balance"])
            k = owned("accounts", a, i, "customers", a["cif"])
            if a["bridge"]:
                accounts[a["bridge"]].append(a)
            owners_at_close = [
                r
                for r in holder[i]
                if r["role"] == P["rules"]["attribution"]["holderRole"]
            ]
            complete_shares = (
                all(0 <= v["share_bp"] <= 10000 for v in owners_at_close)
                and sum(v["share_bp"] for v in owners_at_close) == 10000
            )
            for rel in holder[i]:
                o = local["customers", rel["cif"]]
                share = rel["share_bp"]
                public_share = share if 0 <= share <= 10000 else None
                rec = add(
                    "holders",
                    dict(
                        rel,
                        currency=a["currency"],
                        owner=o,
                        share_bp=public_share,
                        allocated_balance=None,
                    ),
                    rel["event"],
                    o,
                )
                if (
                    o
                    and o != k
                    and rel["role"] == P["rules"]["attribution"]["holderRole"]
                ):
                    self.attach(o, a)
                if (
                    rel["role"] == P["rules"]["attribution"]["holderRole"]
                    and complete_shares
                    and a["balance"] is not None
                ):
                    rec["allocated_balance"] = a["balance"] * rel["share_bp"] / 10000
                self.links["accounts", i]["holders"].append(rec)
        shares = group(
            [
                r
                for r in data["security"]
                if active(r, day, cut) and r["facility"] in regs["facility"]
            ],
            "pledge",
        )
        security = group(list(chain.from_iterable(shares.values())), "facility")
        pledges = {}
        for r in sorted(
            effective(data["pledges"], day, cut, ("pledge", "valued")),
            key=lambda v: v["valued"],
        ):
            if r["valued"] <= day and r["recorded"][:10] <= cut:
                r["usd"] = exchange(fx, r["currency"], r["amount"])
                r["shared"] = len({s["facility"] for s in shares[r["pledge"]]}) > 1
                pledges[r["pledge"]] = r
        for i, r in pledges.items():
            add("pledges", r, i)
        weights = group([r for r in data["weights"] if active(r, day, cut)], "facility")
        for r in fx_rows:
            add("fx", r, (r["currency"], r["valued"]))
        self.book = 0
        self.unassigned = 0
        self.missing = 0

        def contribution(row, k, val, component):
            if component not in P["gross"]:
                val = 0
            row["gross_usd"] = val
            row["root"] = people[k]["root"] if k else None
            row["attributed"] = bool(k and row["root"])
            if val is None or (
                not row["attributed"] and P["rules"]["exposure"]["requireAssignedBook"]
            ):
                self.missing += 1
            else:
                self.book += val
                if not row["attributed"]:
                    self.unassigned += val

        for f in data["lines"]:
            i = f["facility"]
            if i not in regs["facility"]:
                continue
            owner = owned("lines", f, i, "borrowers", f["borrower_id"])
            legs = sorted(
                accounts[f["bridge"]],
                key=lambda r: r["account"],
                reverse=P["rules"]["allocation"]["accountOrder"] == "descending",
            )
            require(
                legs and all(a["currency"] == f["currency"] for a in legs),
                "missing servicing bridge",
            )
            known = {x for x in [owner, *[a["owner"] for a in legs]] if x}
            require(len(known) <= 1, "conflicting servicing owner")
            verified = owner if all(a["owner"] == owner for a in legs) else None
            f["joint_owner"] = verified
            commit = exchange(
                fx, f["currency"], f[P["rules"]["exposure"]["inputs"]["commitment"]]
            )
            balance = 0
            previous = 0
            independent = (
                P["rules"]["allocation"]["bridgeMode"] == "reconciled individual"
            )
            for leg in legs:
                leg["facility"] = i
                if leg["_cert"] is None or previous is None:
                    previous = None
                    continue
                balance += leg["_cert"]
                value = exchange(fx, f["currency"], balance)
                leg["drawn_usd"] = value - previous if value is not None else None
                if independent and value is not None:
                    leg["drawn_usd"] = exchange(fx, f["currency"], leg["_cert"])
                previous = value
                self.links["accounts", leg["account"]]["lines"].append(f)
            if independent and previous is not None:
                require(
                    sum(leg["drawn_usd"] for leg in legs) == previous,
                    "unreconciled bridge conversion",
                )
            require(0 <= balance <= f["committed"], "drawn bounds")
            f.update(
                drawn_usd=previous,
                undrawn_usd=compute(
                    "balances", "undrawn", committed=commit, drawn=previous
                ),
                commitment_usd=commit,
                utilization_pct=compute(
                    "balances", "utilization", drawn=previous, committed=commit
                ),
            )
            contribution(f, verified, commit, "commitment")
            self.links["lines", i]["accounts"] = legs
            self.links["lines", i]["postings"] = [
                p
                for a in legs
                for p in self.links["accounts", a["account"]]["postings"]
            ]
            f["shared"] = False
            for s in security[i]:
                asset = pledges.get(s["pledge"])
                if not asset:
                    continue
                f["shared"] |= asset["shared"]
                self.links["lines", i]["pledges"].append(asset)
                self.links["pledges", s["pledge"]]["lines"].append(f)
                if owner:
                    self.attach(owner, asset)
            if previous is not None:
                for r in distribute(f, legs, weights[i]):
                    r["facility"] = i
                    r["owner"] = verified
                    add("allocations", r, (i, r["branch"]), verified)
                    self.links["lines", i]["allocations"].append(r)
            if not verified:
                for x in known:
                    self.unknown[x, "exposure"].add(("lines", i))
        for r in data["sureties"]:
            if r["guarantee"] in regs["guarantee"]:
                k = owned("sureties", r, r["guarantee"], "borrowers", r["obligor"])
                contribution(
                    r,
                    k,
                    exchange(
                        fx,
                        r["currency"],
                        r[P["rules"]["exposure"]["inputs"]["guaranteeFace"]],
                    ),
                    "guaranteeFace",
                )
        mark_rows = group(
            effective(data["marks"], day, cut, ("trade", "valued")), "trade"
        )
        for r in data["trades"]:
            i = r["trade"]
            k = local.get(("counterparties", r["cp_id"]))
            if i in regs["trade"]:
                k = owned("trades", r, i, "counterparties", r["cp_id"])
            selected = []
            for m in mark_rows[i]:
                if (from_day or START) <= m["valued"] <= day and m["recorded"][
                    :10
                ] <= cut:
                    m["owner"] = k
                    m["constant_usd"] = exchange(
                        fx,
                        m["currency"],
                        m[P["rules"]["exposure"]["inputs"]["closingMark"]],
                    )
                    m["historical_usd"] = amount(
                        m["amount"], rate_history.get((m["currency"], m["valued"]))
                    )
                    m["usd"] = m["historical_usd"]
                    owned(
                        "marks",
                        m,
                        (i, m["valued"]),
                        "counterparties",
                        r["cp_id"],
                        m["valued"],
                    )
                    self.links["trades", i]["marks"].append(m)
                    if m["valued"] == day:
                        selected.append(m["usd"])
            if i in regs["trade"]:
                contribution(
                    r, k, selected[0] if len(selected) == 1 else None, "closingMark"
                )
        for t in ["branches", "weights", "security", "co_borrowers"]:
            for r in data[t]:
                if active(r, day, cut):
                    key = "account" if t == "branches" else "facility"
                    parent = "accounts" if t == "branches" else "lines"
                    if (parent, r[key]) not in self.byid:
                        continue
                    add(t, r, r["event"])
                    self.links[parent, r[key]][t].append(r)
                    if t == "co_borrowers":
                        other = local["borrowers", r["borrower_id"]]
                        if "verified_joint" in data:
                            require(
                                (r["facility"], r["borrower_id"])
                                in data["verified_joint"],
                                "unverified joint claim",
                            )
                        if other:
                            self.links["parties", other]["obligations"].append(
                                self.byid[parent, r[key]]
                            )
        if "verified_joint" in data:
            facilities = {f["facility"]: f["borrower_id"] for f in self.rows["lines"]}
            require(
                all(
                    data["assigned_primary"].get(f) == b for f, b in facilities.items()
                ),
                "unverified primary borrower",
            )
            require(
                {(r["facility"], r["borrower_id"]) for r in self.rows["co_borrowers"]}
                == {pair for pair in data["verified_joint"] if pair[0] in facilities},
                "incomplete joint assignments",
            )
        for k, p in people.items():
            own = self.links["parties", k]
            self.totals(p, [k], "personal" if p["kind"] == "person" else "entity")
            if p["is_root"]:
                q = add("groups", dict(p), k)
                self.links["groups", k].update(own)
                bad = desc[k] & self.quarantine
                self.totals(
                    q,
                    [k, *sorted(desc[k] - bad)],
                    "group" if p["kind"] == "company" else "personal",
                )
                q.update(
                    acquired_members=None,
                    acquired_drawn_usd=None,
                    acquired_share_pct=None,
                )
                if k in previous_members and not bad:
                    added = (desc[k] | {k}) - previous_members[k]
                    snapshot = {"_key": ("acquired", k), "party": k}
                    self.totals(snapshot, added, "group")
                    q.update(
                        acquired_members=len(added),
                        acquired_drawn_usd=snapshot["drawn_usd"],
                        acquired_share_pct=percent(
                            snapshot["drawn_usd"], q["drawn_usd"]
                        ),
                        _acquired=sorted(added),
                    )
                if bad:
                    q["_uncertain_relations"] = set(
                        q.get("_uncertain_relations", ())
                    ) | {
                        "members",
                        "descendants",
                        "lines",
                        "accounts",
                        "marks",
                        "trades",
                        "postings",
                        "sureties",
                        "allocations",
                        "pledges",
                        "obligations",
                        "holders",
                        "statements",
                    }
                    q.update(balances({"primary": [], "joint": []}, True))
                    q.update(
                        members=None,
                        gross_usd=None,
                        headroom_usd=None,
                        facility_count=None,
                        drawn_usd=None,
                        undrawn_usd=None,
                        collateral_usd=None,
                        attribution_issue="uncertain ancestry",
                    )
        for k, p in people.items():
            if p["root"]:
                rel = [self.byid["groups", p["root"]]]
                self.links["parties", k]["group"] = rel
                self.links["groups", k]["group"] = rel
        if trace_history:
            from .contract import dateplus

            boundaries = sorted(
                {
                    START,
                    *[r["valid_from"] for r in data["parties"]],
                    *[r["valid_from"] for r in data["edges"]],
                    *[
                        dateplus(r["valid_until"], 1)
                        for r in data["edges"]
                        if r["valid_until"] != OPEN
                    ],
                }
            )
            snapshots = {}
            for event in self.rows["postings"]:
                epoch = max(x for x in boundaries if x <= event["booked"][:10])
                if epoch not in snapshots:
                    historic = {
                        r["party"]: dict(r)
                        for r in data["parties"]
                        if active(r, epoch, cut)
                    }
                    relations = direct(data["edges"], epoch, cut)
                    inferred = graph.scope(release, packet, relations, raw_links)
                    ownership(
                        historic,
                        data["edges"],
                        data["declarations"],
                        relations,
                        inferred,
                        epoch,
                        cut,
                    )
                    snapshots[epoch] = {k: p["root"] for k, p in historic.items()}
                event["historical_root"] = snapshots[epoch].get(event["owner"])
                event["reporting_root"] = people.get(event["owner"], {}).get("root")
        if flows:
            # The qualifying contract predicate must not narrow the movement numerator.
            grouped = Counter()
            for (k, c), lines in by_currency(self.rows["lines"]).items():
                parent = people[k]["root"]
                row = add(
                    "movements",
                    {
                        "party": k,
                        "currency": c,
                        "root": parent,
                        "name": people[k]["name"],
                        "parent_country": people[parent]["country"] if parent else None,
                    },
                    (k, c),
                )
                links = self.links[row["_key"]]
                links["company"] = [people[k]]
                links["group"] = self.links["parties", k]["group"]
                links["lines"] = lines
                for name in ("accounts", "postings"):
                    links[name] = unique(
                        x for line in lines for x in self.links[line["_key"]][name]
                    )
                moves = [x["delta"] for x in links["postings"]]
                row.update(
                    movement_minor=sum(moves),
                    entry_count=len(moves),
                    inflow_minor=sum(max(0, x) for x in moves),
                    outflow_minor=sum(max(0, -x) for x in moves),
                )
                if parent:
                    grouped[parent, c] += sum(moves)
            for row in self.rows["movements"]:
                row["group_movement_minor"] = (
                    grouped[row["root"], row["currency"]] if row["root"] else None
                )
        for kind in (
            "accounts",
            "postings",
            "lines",
            "sureties",
            "trades",
            "marks",
            "ratings",
            "limits",
            *DIRS.values(),
        ):
            for row in self.rows[kind]:
                k = row.get("owner")
                if k in people:
                    self.links[row["_key"]]["company"] = [people[k]]

    def attach(self, k, r):
        self.links["parties", k][r["_key"][0]].append(r)

    def totals(self, p, ids, scope):
        rel = self.links[p["_key"]]
        for t in [
            "lines",
            "sureties",
            "trades",
            "accounts",
            "pledges",
            "postings",
            "allocations",
            "marks",
        ]:
            rel[t] = unique(r for k in ids for r in self.links["parties", k][t])
        all_items = rel["lines"] + rel["sureties"] + rel["trades"]
        line_issues = any(
            self.unknown[k, t] for k in ids for t in ("exposure", "lines")
        )
        issues = line_issues or any(
            self.unknown[k, t] for k in ids for t in ("sureties", "trades")
        )
        selected = [r for r in all_items if r.get("joint_owner", r.get("owner")) in ids]
        known = sum(r["gross_usd"] or 0 for r in selected)
        missing = any(r["gross_usd"] is None for r in selected)
        cap = (
            policy(rel["limits"], scope, self.day, self.cut)
            if not self.unknown[p["party"], "limits"]
            else None
        )
        exposures = balances(
            {
                role: unique(r for k in ids for r in self.links["parties", k][path])
                for role, path in BINDINGS["roles"].items()
            },
            line_issues,
        )
        gross = None if issues or missing else known
        p.update(
            **exposures,
            known_usd=(
                known
                if gross is not None
                or P["rules"]["exposure"]["showKnownWhenIncomplete"]
                else None
            ),
            gross_usd=gross,
            scope=scope,
            limit_usd=cap,
            headroom_usd=(
                compute("limits", "headroom", cap=cap, observed=gross) if cap else None
            ),
            facility_count=(
                None
                if any(self.unknown[k, "lines"] for k in ids)
                else len(rel["lines"])
            ),
            members=len(ids),
            collateral_usd=(
                None
                if line_issues or any(r["usd"] is None for r in rel["pledges"])
                else sum(r["usd"] for r in rel["pledges"])
            ),
            attribution_issue=", ".join(
                filter(
                    None,
                    (
                        p.get("ownership_issue"),
                        "unresolved identity" if issues else None,
                        "missing value" if missing else None,
                    ),
                )
            )
            or None,
        )


def balances(roles, unknown):
    result = {"attribution_basis": P["attribution"]}
    for basis, include in P["populations"].items():
        lines = unique(row for role in include for row in roles[role])

        def total(field, lines=lines):
            vals = [r[field] for r in lines]
            return None if unknown or None in vals else sum(vals)

        drawn, committed = total("drawn_usd"), total("commitment_usd")
        values = {
            "drawn_usd": drawn,
            "commitment_usd": committed,
            "utilization_pct": compute(
                "balances", "utilization", drawn=drawn, committed=committed
            ),
        }
        if basis == "primary":
            values["undrawn_usd"] = total("undrawn_usd")
        result.update({basis + "_" + k: v for k, v in values.items()})
        if basis == P["attribution"]:
            result.update(values, undrawn_usd=total("undrawn_usd"))
            candidates = (
                [r for r in lines if r["commitment_usd"]]
                if drawn is not None and committed
                else []
            )
            candidates.sort(
                key=lambda r: r["facility"],
                reverse=P["rules"]["balances"]["busiestTie"] == "descending",
            )
            busiest = max(
                candidates,
                key=lambda r: Fraction(r["drawn_usd"], r["commitment_usd"]),
                default={},
            )
            result.update(
                busiest_product=busiest.get("product"),
                busiest_facility=busiest.get("facility"),
                busiest_pct=busiest.get("utilization_pct"),
                _included=sorted(r["facility"] for r in lines),
                _excluded=sorted(
                    {r["facility"] for r in roles["joint"]}
                    - {r["facility"] for r in lines}
                ),
            )
    return result
