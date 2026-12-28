"""Source-side calculations for the unmodified corporate book, independent of query execution."""

import re
from collections import Counter, defaultdict
from datetime import date
from functools import lru_cache

from harbor.contract import reference
from scripts.credit_bank import BANK, rates
from scripts.portfolio_cohorts import join
from scripts.portfolio_controls import DAY, SEED, book
from scripts.portfolio_verify import check_projection, rounded


@lru_cache(None)
def records():
    data, values = book()
    import json

    from harbor.native import fingerprint, root
    from scripts.credit_data import extend

    inventory = json.loads((root() / "releases" / BANK / "inventory.json").read_text())[
        "parts"
    ]
    for i, packet in enumerate(data):
        extend(packet, i * 125, SEED, bank=True)
        if not i:
            packet["fx"] = list(rates(SEED))
        for name, control in inventory[str(i)].items():
            assert fingerprint(packet[name]) == control, (i, name)
    return join(data), values


@lru_cache(None)
def view(day, cut):
    data, values = records()
    byreg = {r[4]: r[0] for r in data["parties"] if r[10] <= day <= r[11]}
    owner = {
        r[0]: byreg[r[3]]
        for t in ("borrowers", "customers", "subjects", "counterparties")
        for r in data[t]
        if r[9] <= day <= r[10] and r[11][:10] <= cut and r[3] in byreg
    }

    def root_at(k, at):
        parents = {
            r[2]: r[1]
            for r in data["edges"]
            if r[3] == "control"
            and r[5] <= at <= r[6]
            and r[7][:10] <= cut
            and not r[-1]
        }
        seen = set()
        while k in parents:
            assert k not in seen
            seen.add(k)
            k = parents[k]
        return k

    roots = {p: root_at(p, day) for p in byreg.values()}
    fx = {(r[0], r[2]): r[4] for r in rates(SEED)}

    def usd(n, c, d=day):
        return rounded(n * fx[c, d], 1000000) if (c, d) in fx else None

    filing = defaultdict(lambda: defaultdict(set))
    for r in data["filings"]:
        if (
            r[5] <= day <= r[6]
            and r[7][:10] <= cut
            and r[8]
            and (r[4] == "primary" or r[2] == "site")
        ):
            filing[r[1]][r[2]].add(r[3])
    branches = {r[1]: r[2] for r in data["branches"] if r[3] <= day <= r[4]}
    accounts = {r[0]: r for r in data["accounts"] if r[6] <= day <= r[7]}
    closes = {r[0]: r[2] for r in data["statements"] if r[1] == day}
    bridges = defaultdict(list)
    for account, row in accounts.items():
        bridges[row[2]].append(account)
    lines = {r[0]: r for r in data["lines"] if r[8] <= day <= r[9]}
    drawn = Counter()
    gross = Counter()
    for r in lines.values():
        who = owner[r[1]]
        drawn[who] += usd(sum(closes[a] for a in bridges[r[2]]), r[4])
        gross[who] += usd(r[5], r[4])
    sureties = Counter()
    for r in data["sureties"]:
        if r[6][:10] <= day <= r[5]:
            gross[owner[r[1]]] += usd(r[3], r[2])
            sureties[owner[r[1]]] += 1
    marks = {(r[0], r[1]): r for r in data["marks"] if r[4][:10] <= cut}
    for r in data["trades"]:
        if (r[0], day) in marks:
            mark = marks[r[0], day]
            gross[owner[r[1]]] += usd(mark[3], mark[2])
    if day == DAY:
        grouped = Counter()
        for k, v in gross.items():
            grouped[roots[k]] += v
        assert all(grouped[k] == v[1] for k, v in values.items())
    return locals()


def direct(key, a):
    q = a["request"]
    day = q["day"]
    k = q["subjects"][0] if q["subjects"] else None
    family, variant = key.split(".")
    p = a["ask"]["plan"]
    cut = (
        "2026-01-31"
        if key in ("G1.late_restated", "C1.corrected", "F2.correction", "F6.corrected")
        else day
    )
    assert (p["known_at"] or day) == cut
    v = view(day, cut)
    d, values = v["data"], v["values"]
    owner, roots, gross, usd, lines, accounts, balances, filings = (
        v[x]
        for x in [
            "owner",
            "roots",
            "gross",
            "usd",
            "lines",
            "accounts",
            "closes",
            "filing",
        ]
    )
    members = {m for m, r in roots.items() if r == k}

    def field(who, f):
        return next(iter(filings[who][f]), None)

    def rows(**row):
        return [row]

    if key in ("I1.proven_absence", "I1.possible_owner"):
        return rows(gross_usd=gross[k], attribution_issue=None)
    if key == "I1.multiple_ids":
        return [
            {"borrower_id": r[0], "owner": k}
            for r in d["borrowers"]
            if owner.get(r[0]) == k
        ]
    if key == "I2.duplicate":
        return [{"cif": r[0]} for r in d["customers"] if owner.get(r[0]) == k]
    if key == "I2.alias":
        alias = q["question"].split("alias ")[-1].strip("?")
        return [
            {"legal_name": r[1], "registration": r[4]}
            for r in d["parties"]
            if alias in r[2].split("|")
        ]
    if family in ("I1", "I2") or key == "P4.source_only":
        text = q["question"]
        source, ident = next(
            (t, r[0])
            for t in ("borrowers", "subjects", "customers")
            for r in d[t]
            if r[0] in text
        )
        row = {
            "owner": owner[ident],
            "identity": "matched",
            {"borrowers": "borrower_id", "subjects": "subject_id", "customers": "cif"}[
                source
            ]: ident,
        }
        if family == "I1":
            row["count"] = sum(
                x[1] == ident and x[6][:10] <= day <= x[5] for x in d["sureties"]
            )
        if family == "P4":
            row["count"] = sum(x[1] == ident for x in lines.values())
        return [row]
    if family in ("I3", "G3"):
        children = {
            r[2]
            for r in d["edges"]
            if r[1] == k and r[3] == "control" and r[5] <= day <= r[6] and not r[-1]
        }
        guarantees = set(v["sureties"])
        if variant == "same_variable":
            flag = len(children & guarantees) >= 2
        elif family == "I3":
            flag = bool(members & guarantees)
        elif "universal" in variant:
            flag = children <= guarantees and (variant == "universal" or bool(children))
        else:
            flag = any(
                field(x, "registration") == "CA" for x in (members - {k}) & guarantees
            )
        return rows(flag=flag)
    if family == "G1":
        if variant == "standalone":
            return rows(
                root=roots[k],
                descendant_count=len(members) - 1,
                standalone=len(members) == 1,
                gross_usd=gross[k],
            )
        if variant == "no_products":
            return rows(gross_usd=gross[k], group_gross_usd=values[k][1])
        if variant in ("deep_chain", "diamond", "minority"):
            return rows(descendant_count=len(members) - 1, members=len(members))
        return rows(root=roots[k])
    if family == "G2":
        if variant == "onboarding":
            return rows(
                registration=next(r[4] for r in d["parties"] if r[0] == k),
                country=field(k, "registration"),
                gross_usd=gross[k],
            )
        return rows(root=roots[k], attribution_issue=None)
    if family == "C1":
        if variant == "separate_roles":
            return rows(
                country=field(k, "registration"),
                headquarters=field(k, "headquarters"),
                risk_country=field(k, "risk_country"),
            )
        if variant == "sites":
            return rows(sites=sorted(filings[k]["site"]))
        if "registration" in variant:
            return rows(country=field(k, "registration"))
        if variant == "mixed_business":
            return [{"party": x, "activity": field(x, "activity")} for x in members]
        if variant == "industry_mismatch":
            return [
                {
                    "party": x,
                    "activity": field(x, "activity"),
                    "section": reference(day)["section"].get(field(x, "activity")),
                }
                for x in roots
                if field(x, "registration") == "CA"
            ]
        return rows(
            activity=field(k, "activity"),
            section=reference(day)["section"].get(field(k, "activity")),
        )
    if family in ("C2", "C3"):
        reviews = [
            r
            for r in d["ratings"]
            if owner.get(r[1]) == k and r[4] <= day and r[5][:10] <= cut
        ]
        candidates = [r for r in reviews if r[0] not in {v[7] for v in reviews}]
        newest = max((r[4] for r in candidates), default="")
        top = [r for r in candidates if r[4] == newest]
        reason = (
            "missing review"
            if not top
            else (
                "tied reviews"
                if len(top) > 1
                else (
                    "withdrawn"
                    if top[0][6] != "active"
                    else (
                        "stale"
                        if (date.fromisoformat(day) - date.fromisoformat(newest)).days
                        > 365
                        else None
                    )
                )
            )
        )
        grade = top[0][2] if not reason else None
        return rows(
            grade=grade, grade_issue=reason, band=reference(day)["band"].get(grade)
        )
    own = [r for r in lines.values() if owner[r[1]] == k]
    local = {n: r for n, r in accounts.items() if owner[r[1]] == k}
    if family == "F8":
        _, gp, _, unused, cap, _ = values[k]
        check_projection(a, gp, unused, cap)
        return rows(
            gross_usd=gp,
            undrawn_usd=unused,
            **({} if variant == "scenario_only" else {"limit_usd": cap}),
        )
    if key == "P4.selected":
        return rows(drawn_usd=v["drawn"][k])
    if key == "P4.empty":
        return [{"party": x} for x in roots if field(x, "registration") == "BR"]
    if family == "F1" or key in (
        "F2.utc_before",
        "F2.utc_after",
        "F2.value_date",
        "F2.historical",
        "F2.restated",
    ):
        assert p["since"] == "2025-12-01" and p["date_basis"] == (
            "value" if variant == "value_date" else "booking"
        )
        if variant == "restated":
            assert p["membership_at"] == "2025-11-30"
        entry = re.search(r"entry (\d+) of account (\w+)", q["question"])
        out = []
        for r in d["postings"]:
            if (
                r[0] not in local
                or r[3 if variant == "value_date" else 2][:7] != "2025-12"
                or r[-1][:10] > cut
            ):
                continue
            if entry:
                if (r[0], r[1]) != (entry[2], int(entry[1])):
                    continue
                prop = "counterparty" if "counterparty" in variant else "purpose"
                out.append(
                    {
                        "account": r[0],
                        "seq": r[1],
                        prop: r[9 if prop == "counterparty" else 8],
                    }
                )
                continue
            row = {"account": r[0], "seq": r[1], "delta": r[4], "currency": r[5]}
            if family == "F1":
                row.update(event_type=r[6], reversal=r[7])
            elif variant == "historical":
                row.update(historical_root=v["root_at"](k, r[2][:10]))
            elif variant == "restated":
                row.update(reporting_root=v["root_at"](k, "2025-11-30"))
            elif variant == "value_date":
                row.update(value_day=r[3])
            else:
                row.update(booked=r[2])
            out.append(row)
        return out
    if family in ("F2", "P4") or key == "F5.branches":
        out = []
        for n, r in local.items():
            item = {"account": n, "balance": balances[n], "currency": r[3]}
            if variant in ("opened", "dormant", "reopened"):
                item["opened"] = r[6]
            if variant in ("branch", "branches"):
                item["branch"] = v["branches"][n]
            if variant == "branches":
                if r[5] != "servicing":
                    continue
                item["facility"] = next(x[0] for x in own if x[2] == r[2])
            out.append(item)
        return out
    if family in ("I4", "F3") or key in ("F5.multiple_accounts", "F5.owner_conflict"):
        joint = {
            r[1]
            for r in d["co_borrowers"]
            if r[4] <= day <= r[5] and owner.get(r[2]) == k
        }
        own = [r for r in lines.values() if owner[r[1]] == k or r[0] in joint]
    if family == "I4" or key == "F5.owner_conflict":
        return [
            {
                "facility": r[0],
                "borrower_id": r[1],
                "attributed": True,
                "joint_owner": owner[r[1]],
            }
            for r in own
        ]
    if family == "F3":
        return [
            {"facility": r[0], "maturity": r[6]}
            for r in own
            if not variant.startswith("day") or day < r[6] <= "2026-03-31"
        ]
    if family == "F6":
        if variant in ("nov30", "nov28", "negative", "stale", "parity"):
            dates = {
                "nov30": ["2025-11-30"],
                "nov28": ["2025-11-28"],
                "negative": ["2025-11-30", DAY],
            }.get(variant, [DAY])
            return [
                {
                    "trade": t,
                    "valued": when,
                    "amount": m[3],
                    "currency": m[2],
                    "usd": usd(m[3], m[2], when),
                }
                for (t, when), m in v["marks"].items()
                if t == k and when in dates
            ]
        m = v["marks"].get((k, day))
        return rows(trade=k, gross_usd=usd(m[3], m[2]) if m else None)
    if key == "F5.multiple_accounts":
        return [
            {
                "facility": r[0],
                "drawn_usd": usd(sum(balances[n] for n in v["bridges"][r[2]]), r[4]),
                "commitment_usd": usd(r[5], r[4]),
            }
            for r in own
        ]
    if family == "F5":
        assets = {
            r[2]
            for r in d["security"]
            if r[1] in lines
            and owner[lines[r[1]][1]] in members
            and r[3] <= day <= r[4]
        }
        latest = {
            r[0]: r
            for r in sorted(d["pledges"], key=lambda x: x[3])
            if r[0] in assets and r[3] <= day
        }
        value = sum(usd(r[4], r[2]) for r in latest.values())
        return rows(
            gross_usd=values[k][1],
            collateral_usd=value,
            **(
                {"stressed_collateral_usd": value * 0.8} if variant == "haircut" else {}
            ),
        )
    if family == "F4":
        moves = Counter()
        for r in d["postings"]:
            if r[2][:7] == "2025-12" and r[0] in accounts:
                acc = accounts[r[0]]
                if acc[5] == "servicing":
                    moves[owner[acc[1]], acc[3]] += r[4]
        sharing = Counter(
            r[2] for r in d["security"] if r[1] in lines and r[3] <= day <= r[4]
        )
        shared = {
            r[1] for r in d["security"] if sharing[r[2]] > 1 and r[3] <= day <= r[4]
        }
        due = {
            r[4]
            for r in own
            if day < r[6] <= "2026-03-31"
            and (variant != "shared_subset" or r[0] in shared)
        }
        return [
            {
                "currency": c,
                "movement_minor": moves[k, c],
                "group_movement_minor": sum(
                    n
                    for (x, cc), n in moves.items()
                    if cc == c and roots[x] == roots[k]
                ),
            }
            for c in due
            if moves[k, c] < 0
        ]
    if family == "F7":
        out = []
        for r in own:
            drawn = Counter()
            total = 0
            for n in sorted(v["bridges"][r[2]]):
                drawn[v["branches"][n]] += usd(total + balances[n], r[4]) - usd(
                    total, r[4]
                )
                total += balances[n]
            unused = usd(r[5], r[4]) - usd(total, r[4])
            weights = {
                x[2]: x[3] for x in d["weights"] if x[1] == r[0] and x[5] <= day <= x[6]
            }
            allocations = {b: w * unused // 10000 for b, w in weights.items()}
            ranked = sorted(weights, key=lambda b: (-(weights[b] * unused % 10000), b))
            for b in ranked[: unused - sum(allocations.values())]:
                allocations[b] += 1
            out.extend(
                {
                    "facility": r[0],
                    "branch": b,
                    "allocated_usd": n + allocations[b] if b in allocations else None,
                }
                for b, n in drawn.items()
            )
        return out
    raise ValueError(key)
