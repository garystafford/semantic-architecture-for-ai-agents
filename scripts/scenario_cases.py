"""Private native contrast packs. Never used to resolve a production query."""

import gzip
import itertools
import json
import os
import sys
from collections import Counter
from functools import lru_cache
from pathlib import Path

from harbor.contract import (
    FIELDS,
    MONTHS,
    OPEN,
    START,
    canonical,
    dateplus,
    digest,
    stamp,
)
from harbor.native import fingerprint, root
from scripts.generate_sources import reference_rows
from scripts.publish_graph import verify

D = "2025-12-31"
NOV = "2025-11-30"
JAN = "2026-01-31"
DELAY = "2026-01-03"


def cases():
    return {
        k: v.split()
        for k, v in json.loads(
            Path("tests/fixtures/scenarios.json").read_text()
        ).items()
    }


def observations(family, variant):
    """Cases live in isolated namespaces. A repeated local ID here is never global."""
    out = {t: [] for t in FIELDS}

    def put(t, *values):
        row = dict(zip(FIELDS[t], values, strict=True))
        out[t].append(row)
        return row

    def event():
        return "E" + str(sum(map(len, out.values())))

    def register(
        kind,
        key,
        owner,
        currency,
        bridge="",
        lo=START,
        hi=OPEN,
        early="",
        state="issued",
    ):
        return put(
            kind + "_register",
            key,
            owner,
            currency,
            lo,
            hi,
            early,
            state,
            bridge,
            stamp(lo),
        )

    def filing(
        k, role, code, designation="primary", start=START, recorded=START, replaces=""
    ):
        return put(
            "filings",
            event(),
            k,
            role,
            code,
            designation,
            start,
            OPEN,
            stamp(recorded),
            1,
            replaces,
        )["event"]

    def local(
        t,
        i,
        k,
        options=None,
        optional=0,
        lo=START,
        hi=OPEN,
        known=None,
        authority="Registry",
    ):
        p = people[k]
        attrs = [
            p[f]
            for f in (
                "legal_name",
                "jurisdiction",
                "registration",
                "tax_id",
                "postal",
                "formed",
                "city",
            )
        ]
        if options is not None:
            attrs = ["Anonymous", "CA", "", "", "", "", ""]
        return put(
            t,
            i,
            *attrs,
            lo,
            lo,
            hi,
            stamp(known or lo),
            ",".join("R" + v for v in (options or [])),
            authority if options is not None else "",
            optional,
        )

    def control(x, y, kind="control", lo=START, hi=OPEN, known=None, disputed=0):
        put(
            "edges",
            event(),
            x,
            y,
            kind,
            7000 if kind == "control" else 2000,
            lo,
            hi,
            stamp(known or lo),
            disputed,
        )

    def rate(
        subject,
        grade="BBB",
        when=NOV,
        known=None,
        state="active",
        replaces="",
        scale="HC-6-v1",
    ):
        return put(
            "ratings",
            event(),
            subject,
            grade,
            scale,
            when,
            stamp(known or when),
            state,
            replaces,
            "stable",
        )["review"]

    def limit(
        key,
        cap=112,
        decision="approved",
        scope="group",
        cc="USD",
        basis="gross",
        hi=OPEN,
        replaces="",
    ):
        put(
            "limits",
            key,
            "SP",
            scope,
            basis,
            cap,
            cc,
            decision,
            "Committee",
            START,
            hi,
            stamp(START),
            replaces,
        )

    def account(
        k,
        key,
        bridge,
        c,
        delta,
        branch="A",
        begin=START,
        end=OPEN,
        opening=10000,
        together=False,
    ):
        register("account", key, "C" + k, c, bridge, begin, end)
        put(
            "accounts",
            key,
            "C" + k,
            bridge,
            c,
            branch,
            "servicing" if bridge else "deposit",
            begin,
            end,
            opening,
            stamp(begin),
        )
        switch = variant == "branch"
        put(
            "branches",
            event(),
            key,
            branch,
            begin,
            NOV if switch else end,
            stamp(begin),
        )
        if switch:
            put("branches", event(), key, "W", "2025-12-01", end, stamp("2025-12-01"))
        put(
            "holders",
            event(),
            key,
            "C" + k,
            "owner",
            7000 if together else 10000,
            begin,
            end,
            stamp(begin),
        )
        if together:
            put("holders", event(), key, "CB", "owner", 3000, begin, end, stamp(begin))

        def post(i, when, amount, typ, reverse=0):
            return put(
                "postings",
                key,
                i,
                when,
                dateplus(when[:10], 1),
                amount,
                c,
                typ,
                reverse,
                "invoice" if i % 2 else "",
                "merchant" if i % 2 else "",
                when,
            )

        money = []
        if begin <= D <= end:
            money = list(delta) if isinstance(delta, list) else [delta]
            for j, v in enumerate(money, 1):
                when = stamp(max(begin, "2025-12-16"))
                if variant.startswith("utc_") or variant == "value_date":
                    when = (
                        "2025-11-30T23:59:59Z"
                        if variant != "utc_after"
                        else "2025-12-01T00:00:00Z"
                    )
                reverse = variant == "reversal" and j == 2
                typ = (
                    "reversal"
                    if reverse
                    else (
                        ("draw" if v >= 0 else "repayment")
                        if bridge
                        else (
                            "fee"
                            if variant == "fee"
                            else "deposit" if v >= 0 else "withdrawal"
                        )
                    )
                )
                post(j, when, v, typ, 1 if reverse else 0)
        if end <= JAN:
            residual = -opening - sum(money)
            post(
                len(money) + 1,
                stamp(end),
                residual,
                "repayment" if bridge else "withdrawal",
            )
        for close in sorted(set(MONTHS) | ({end} if end <= JAN else set())):
            if begin <= close <= end:
                values = [
                    v["delta"]
                    for v in out["postings"]
                    if v["account"] == key and v["booked"][:10] <= close
                ]
                put(
                    "statements",
                    key,
                    close,
                    opening + sum(values),
                    len(values),
                    sum(max(0, x) for x in values),
                    sum(max(0, -x) for x in values),
                    int(bool(values)),
                    len(values),
                    stamp(close),
                )

    def line(
        k,
        key,
        c="USD",
        delta=0,
        due=90,
        asset=None,
        lo=START,
        cap=100000,
        opening=10000,
    ):
        end = dateplus(D, due)
        bridge = "Z" + key
        register("facility", key, "B" + k, c, bridge, lo, end)
        put(
            "lines",
            key,
            "B" + k,
            bridge,
            "personal" if person else "revolver",
            c,
            cap,
            end,
            150,
            lo,
            end,
            stamp(lo),
        )
        for j, value in enumerate(delta if isinstance(delta, tuple) else (delta,)):
            account(k, key + str(j), bridge, c, value, chr(65 + j), lo, end, opening)
        asset = asset or "asset" + key
        if not any(r["pledge"] == asset for r in out["pledges"]):
            put("pledges", asset, "property", c, lo, 50000, stamp(lo))
        put("security", event(), key, asset, lo, end, stamp(lo))

    def guarantor(k):
        gu = event()
        register("guarantee", gu, "B" + k, "USD")
        put("sureties", gu, "B" + k, "USD", 100000, "performance", OPEN, stamp(START))

    person = family[0] == "R"
    people = {}
    party_keys = "PABQX" if variant != "deep_chain" else "PABCDEFGH"
    for k in party_keys:
        lo = "2026-01-01" if k == "X" and variant == "onboarding" else START
        cc = "DE" if k == "P" else "CA" if k in ("A", "B") else "JP"
        if family == "G3" and k == "B":
            cc = "GB"
        name = (
            "Aurora"
            if k == "A"
            and variant in ("same_name", "alias", "near_name", "ambiguous_denied")
            or k == "B"
            and variant in ("same_name", "ambiguous_denied")
            else "Aurora " + k
        )
        people[k] = put(
            "parties",
            k,
            name,
            "Aurora|Harbor " + k,
            cc,
            "R" + k,
            "T" + k,
            "00123",
            "City",
            "1990-01-01",
            "person" if person else "company",
            lo,
            OPEN,
            stamp(lo),
        )
        if not (
            k == "A"
            and variant == "unknown"
            or k == "P"
            and variant == "absent_registration"
        ):
            filing(k, "registration", cc, start=lo, recorded=lo)
        if not person and not (k == "P" and variant == "secondary_only"):
            filing(
                k,
                "activity",
                "28" if k == "A" else "64" if k == "P" else "46",
                start=lo,
                recorded=lo,
            )
        for t, key in [
            ("customers", "C"),
            ("borrowers", "B"),
            ("subjects", "S"),
            ("counterparties", "T"),
        ]:
            if person and t == "counterparties":
                continue
            if k == "X" and family == "I1" and t == "borrowers":
                continue
            local(t, key + k, k, lo=lo)
    if variant == "deep_chain":
        for a, b in itertools.pairwise(party_keys):
            control(a, b)
    elif not person and variant not in (
        "standalone",
        "no_children",
        "universal",
        "nonempty_universal",
        "proven_root",
    ):
        control(
            "P",
            "A",
            "minority" if variant == "minority" else "control",
            hi=(
                NOV
                if variant in ("expired", "acquired", "late_current", "late_restated")
                else OPEN
            ),
            disputed=int(variant == "dispute"),
        )
        if variant in (
            "acquired",
            "late_current",
            "late_restated",
            "historical",
            "restated",
        ):
            if variant in ("historical", "restated"):
                out["edges"][-1]["valid_until"] = "2025-12-14"
            control(
                "Q",
                "A",
                lo=(
                    "2025-12-15"
                    if variant in ("historical", "restated")
                    else "2025-12-01"
                ),
                known=DELAY if variant.startswith("late_") else D,
            )
        control("Q" if variant == "across_roots" else "P", "B")
        if variant == "conflicting_roots":
            control("Q", "A")
        if variant == "cycle":
            control("A", "P")
        if variant in ("diamond", "grandchild"):
            control("A", "X")
        if variant == "diamond":
            control("B", "X")
    for k, p in people.items():
        if k == "A" and variant == "missing_declaration":
            continue
        events = [e for e in out["edges"] if e["investee"] == k]
        for recorded in sorted(
            {p["valid_from"]} | {e["recorded"][:10] for e in events}
        ):
            ids = [r["edge"] for r in events if r["recorded"][:10] <= recorded]
            put(
                "declarations",
                event(),
                k,
                "complete" if ids else "none",
                ",".join(ids),
                p["valid_from"],
                OPEN,
                stamp(recorded),
            )
    if family == "I1":
        if variant == "multiple_ids":
            local("borrowers", "BA2", "A")
            line("A", "L")
        if variant in ("possible_owner", "unmatched_empty", "unmatched_active"):
            local("borrowers", "BU", "A", ["A", "X"], 1)
            if variant != "unmatched_empty":
                guarantor("U")
    if family == "I2":
        if variant == "conflicting_registration":
            out["borrowers"][1]["registry_no"] = "RB"
        if variant == "duplicate":
            local("customers", "CA2", "A")
        if variant in ("corrected", "reassigned", "renumbered"):
            local("customers", "id9", "A", hi=D)
            local(
                "customers",
                "id9" if variant != "renumbered" else "id10",
                "B" if variant == "reassigned" else "A",
                lo="2026-01-01",
                known=DELAY if variant == "corrected" else None,
            )
        if variant in ("heuristic", "exclusion", "unbounded"):
            local(
                "subjects",
                "SU",
                "A",
                [] if variant == "unbounded" else ["B"],
                1,
                authority="Registry" if variant == "exclusion" else "shortlist",
            )
    if family == "I3":
        local("borrowers", "BU", "A", ["A", "B"], int(variant == "optional_owner"))
        if variant == "inconsistent":
            local("borrowers", "BU", "A", ["Q"])
        guarantor("U")
    if family == "I4" or variant == "onboarding":
        line(
            "X" if variant == "onboarding" else "A",
            "L",
            lo="2026-01-01" if variant == "onboarding" else START,
        )
        if variant == "uncertain_servicing":
            local("customers", "CU", "A", ["A", "B"])
            out["accounts"][0]["cif"] = out["account_register"][0]["local"] = "CU"
        if variant == "source_only":
            local("borrowers", "BU", "A", ["A", "B"], 1)
            out["lines"][0]["borrower_id"] = out["facility_register"][0]["local"] = "BU"
        if variant == "broken_reference":
            out["lines"][0]["borrower_id"] = "absent"
    if family in ("G1", "G2"):
        line("A", "LX")
    if family == "G3":
        if variant in ("same_sibling", "both", "unknown", "denied"):
            guarantor("A")
        if variant in ("different_sibling", "both"):
            guarantor("B")
        if variant == "grandchild":
            guarantor("X")
            for f in out["filings"]:
                if f["party"] == "X" and f["role"] == "registration":
                    f["code"] = "CA"
    if family == "C1":
        for role, code in [
            ("headquarters", "JP"),
            ("site", "US"),
            ("site", "CA"),
            ("risk_country", "IT"),
        ]:
            filing("P", role, code)
        if variant in ("competing", "secondary_only", "corrected", "edition"):
            filing(
                "P",
                "activity",
                "11" if variant == "edition" else "46",
                "secondary" if variant == "secondary_only" else "primary",
                recorded=DELAY if variant == "corrected" else START,
                replaces=(
                    next(
                        (
                            r["event"]
                            for r in out["filings"]
                            if r["party"] == "P" and r["role"] == "activity"
                        ),
                        "",
                    )
                    if variant in ("corrected", "edition")
                    else ""
                ),
            )
        if variant == "conflicting_registration":
            filing("P", "registration", "IT")
    if family == "C2" and variant != "missing":
        old = rate("SP", "BB" if variant == "upgrade" else "A", dateplus(D, -480))
        if variant == "multiple_subjects":
            local("subjects", "SP2", "P")
        g = "BB" if variant == "downgrade" else "BBB"
        when = dateplus(
            D, {"day365": -365, "day366": -366, "future": 1}.get(variant, -1)
        )
        rate(
            "SP2" if variant == "multiple_subjects" else "SP",
            g,
            when,
            DELAY if variant == "late" else None,
            "withdrawn" if variant == "withdrawn" else "active",
            old if variant == "replaced" else "",
            "other" if variant == "unknown_scale" else "HC-6-v1",
        )
        if variant == "tie":
            rate("SP", "B", when)
    if family == "C3":
        old = rate("SP")
        local(
            "subjects",
            "SU",
            "B",
            ["B"],
            1,
            authority="Registry" if variant == "excluded" else "shortlist",
        )
        rate(
            "SU",
            "B",
            START if variant in ("irrelevant", "supersedes") else D,
            replaces=old if variant == "supersedes" else "",
        )
    return complete(
        family, variant, out, put, line, account, limit, register, rate, local, event
    )


@lru_cache(maxsize=1)
def controls():
    from scripts.scenario_controls import singletons

    return singletons(0, 23, 91, "cases")


def complete(family, v, out, put, line, account, limit, register, rate, local, event):
    if family in ("F1", "F2"):
        delta = {
            "draw": [500, 100],
            "partial_payoff": [-250],
            "payoff": [-10000],
            "reversal": [100, -100],
            "offset": [250, -250],
            "no_entries": [],
            "dormant": [],
            "fee": [-20],
        }.get(v, [150, -30])
        if v in ("fee", "opened", "closed", "reopened"):
            account(
                "A",
                "AC1",
                "",
                "USD",
                delta,
                begin=NOV if v == "opened" else START,
                end=NOV if v in ("closed", "reopened") else OPEN,
            )
            if v == "reopened":
                account("A", "AC2", "", "USD", delta, begin="2025-12-01", opening=0)
        else:
            line("A", "L", delta=delta)
        if v == "gap":
            out["postings"].pop(0)
        if v == "correction":
            row = out["postings"][0]
            out["postings"].append(dict(row, delta=250, recorded=stamp(DELAY)))
            for s in list(out["statements"]):
                if s["close_day"] == D:
                    out["statements"].append(
                        dict(
                            s,
                            credit=s["credit"] + 100,
                            balance=s["balance"] + 100,
                            recorded=stamp(DELAY),
                        )
                    )
                elif s["close_day"] > D:
                    s.update(credit=s["credit"] + 100, balance=s["balance"] + 100)
    if family == "F3":
        due = {
            "day0": 0,
            "day1": 1,
            "day90": 90,
            "day91": 91,
            "expired": -10,
            "renewed": -10,
        }.get(v, 150)
        line("A", "L", due=due, lo="2026-01-02" if v == "future" else START)
        if v == "early":
            out["facility_register"][0]["early"] = NOV
        if v == "cancelled":
            out["facility_register"][0]["state"] = "cancelled"
        if v == "renewed":
            line("A", "M", lo="2025-12-22", due=120)
        register("guarantee", "G", "BA", "USD", hi=dateplus(D, due))
        put(
            "sureties", "G", "BA", "USD", 400, "payment", dateplus(D, due), stamp(START)
        )
    if family == "F4":
        line("P", "P1", "EUR", 40, 150, "joint")
        if v in ("wrong_currency", "day90", "day91"):
            line("A", "A1", "USD", 30, 50)
            line("A", "A2", "EUR", -40, 90 if v == "day90" else 91)
        else:
            line(
                "A",
                "A1",
                "EUR",
                (5, 5) if v == "shared_subset" else (10, 10),
                30,
                None if v == "different_leg" else "joint",
            )
            line(
                "A",
                "A2",
                "EUR",
                -40 if v == "shared_subset" else -80,
                45 if v == "shared_subset" else 230,
                "joint" if v == "different_leg" else None,
            )
    if family in ("F5", "F7"):
        line(
            "A",
            "L",
            delta=(0, 0),
            asset="joint",
            opening=0 if v == "zero_draw" else 5000,
            cap=10100 if v == "residual" else 50000,
        )
        if family == "F5":
            line("B", "M", asset="joint")
        if v == "currency_conflict":
            out["accounts"][0]["currency"] = "GBP"
        if v == "owner_conflict":
            out["accounts"][0]["cif"] = out["account_register"][0]["local"] = "CB"
        if family == "F7" and v != "no_rule":
            weights = {
                "negative": [-1, 10001],
                "incomplete": [10000],
                "invalid_total": [1000, 2000],
                "overlap": [5000, 4000, 1000],
                "residual": [5000, 5000],
            }.get(v, [7000, 3000])
            for k, w in zip("ABA", weights):
                put(
                    "weights",
                    event(),
                    "L",
                    k,
                    w,
                    "AllocationBoard",
                    START,
                    OPEN,
                    stamp(START),
                )
    if family == "F6":
        register("trade", "FX1", "TA", "USD" if v in ("parity", "halfway") else "EUR")
        c = out["trade_register"][0]["currency"]
        put("trades", "FX1", "TA", "swap", "Main", c, stamp(START))
        for j, d in enumerate(sorted(MONTHS + ["2025-11-28"])):
            if v == "missing" and d == D:
                continue
            amount = (
                0
                if v == "zero"
                else (
                    50
                    if v == "halfway"
                    else 10000 + (-j if v == "negative" else j) * 100
                )
            )
            put("marks", "FX1", d, c, amount, stamp(d))
        if v == "duplicate":
            put("marks", "FX1", D, c, 12345, stamp(D))
        if v == "corrected":
            put("marks", "FX1", D, c, 12345, stamp(DELAY))
    if family == "F8":
        for k, opening in zip("ABC", [3300, 3300, 3400], strict=True):
            line("P", k, delta=0, cap=opening + 500, opening=opening)
        if v != "no_cap":
            limit(
                "one",
                113 if v == "equality" else 112,
                decision="proposed" if v == "proposed" else "approved",
                hi=NOV if v == "expired" else OPEN,
                cc="GBP" if v == "wrong_currency" else "USD",
                basis="net" if v == "wrong_basis" else "gross",
            )
        if v in ("ambiguity", "replaced", "revoked"):
            limit(
                "two",
                120,
                decision="revoked" if v == "revoked" else "approved",
                replaces="" if v == "ambiguity" else "one",
            )
    if family.startswith("P"):
        line("A", "L", delta=[70, -20])
        rate("SA")
        limit("one")
        if v == "account_missing":
            out["accounts"].clear()
        if v == "review_missing":
            out["ratings"].clear()
        if v == "absent_packet":
            out["roles"] = None
        if v == "truncated":
            out["postings"].pop()
        if v == "substitution":
            out["postings"][0]["account"] = "substitute"
        if v == "date_change":
            out["postings"][0]["booked"] = stamp(NOV)
        if v == "offset_change":
            out["postings"][0]["delta"] += 10
            out["postings"][1]["delta"] -= 10
        if v == "graph_drift":
            out["edges"][0]["holder"] = "Q"
        if v == "policy_drift":
            out["limits"][0]["cap"] += 1
        if v == "identity_drift":
            out["customers"][0]["company_no"] = "RB"
        if v in ("conflict", "replay"):
            out["postings"].append(
                dict(out["postings"][0], delta=71 if v == "conflict" else 70)
            )
        if v == "source_only":
            local("borrowers", "BU", "A", ["A", "B"], 1)
    if family.startswith("R"):
        if v != "without_products":
            account(
                "A",
                "A1",
                "",
                "USD",
                [300, -120] if v != "overdraft" else [-10400],
                together=v
                in (
                    "joint_owner",
                    "transfer",
                    "complete_shares",
                    "missing_shares",
                    "denied_holder",
                ),
                end=D if v == "closure" else OPEN,
            )
        if v == "transfer":
            out["holders"][-1]["valid_until"] = NOV
            put(
                "holders",
                event(),
                "A1",
                "CX",
                "owner",
                3000,
                "2025-12-01",
                OPEN,
                stamp("2025-12-01"),
            )
        if v == "missing_shares":
            out["holders"][-1]["share_bp"] = -1
        if v == "unresolved":
            local("customers", "CU", "A", ["A", "B"], 1)
            out["accounts"][0]["cif"] = out["account_register"][0]["local"] = "CU"
        if v == "signer":
            put(
                "roles",
                event(),
                "A",
                "external:firm",
                "signatory",
                START,
                OPEN,
                stamp(START),
            )
        if family == "R3" and v != "deposit_only":
            line("P", "LP")
            rate("SP", "R2", scale="personal-1")
            limit("personal", scope="personal")
            if v == "co_borrower":
                put(
                    "co_borrowers",
                    event(),
                    "LP",
                    "BB",
                    "co-borrower",
                    START,
                    OPEN,
                    stamp(START),
                )
    if family.startswith("U"):
        data = controls()
        out = {
            t: [dict(zip(FIELDS[t], r, strict=True)) for r in data[t]] for t in FIELDS
        }
    for values in reference_rows():
        out["fx"].append(dict(zip(FIELDS["fx"], values, strict=True)))
    if v == "stale":
        out["fx"] = [r for r in out["fx"] if r["valued"] != D or r["currency"] != "EUR"]
    if v == "rate_drift":
        out["fx"][0]["rate"] += 1
    return out


def generate(folder):
    os.umask(0o077)
    dest = root() / "private" / folder
    dest.mkdir(exist_ok=False)
    c = Counter()
    for family, variants in cases().items():
        base = dest / family
        base.mkdir()
        manifest = {}
        reference = observations(family, "baseline")
        for v in variants:
            data = observations(family, v)
            broken = False
            try:
                verify(
                    data,
                    [("marks", "FX1", D)] if family == "F6" and v == "missing" else [],
                )
            except (ValueError, KeyError, TypeError):
                broken = True
            intended = (
                reference
                if family.startswith("P")
                and v
                not in (
                    "source_only",
                    "selected",
                    "empty",
                    "nonmatch",
                    "navigation",
                    "drill",
                )
                else data
            )
            entry = {
                "case": family,
                "variant": v,
                "digest": digest(data),
                "expected_inventory": {
                    k: (
                        fingerprint([tuple(r[f] for f in FIELDS[k]) for r in rows])
                        if rows is not None
                        else None
                    )
                    for k, rows in intended.items()
                },
                "changed_tables": [t for t in FIELDS if data[t] != reference[t]],
                "structural_check": "rejected" if broken else "passed",
                "business_result": "unverified",
                "channels": ["REST", "MCP"],
            }
            with gzip.open(base / (v + ".json.gz"), "wt") as sink:
                sink.write(canonical(data))
            manifest[v] = entry
            c["variants"] += 1
            c[entry["structural_check"]] += 1
        with gzip.open(base / "base.json.gz", "wt") as sink:
            sink.write(canonical(reference))
        (base / "manifest.json").write_text(canonical(manifest))
        c["families"] += 1
    (dest / "receipt.json").write_text(canonical(dict(c)))
    print(dict(c))


if __name__ == "__main__":
    generate(sys.argv[1])
