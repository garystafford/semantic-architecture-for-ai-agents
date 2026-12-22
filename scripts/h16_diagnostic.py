"""Post-run diagnostic checks against independently frozen answers. No accuracy score."""

import json
import sqlite3
from collections import Counter, defaultdict

from hc16.contract import require
from scripts.h16_half_data import HOME


def read(p):
    return json.loads(p.read_text())


def compare(key, expected, events, log):
    f, sub = key.split(".")
    v = expected.get("values", {})

    def last(op):
        return events[op][-1] if events[op] else {}

    if log["errors"]:
        return "UI review", log["errors"][0][:85]
    if log["views"] and log["views"][0]["stage"] == "withheld":
        ok = (
            last("find").get("error") == "Access denied"
            and not events["ask"]
            and "Access denied" in log["views"][0]["text"]
        )
        return (
            ("Access blocked", "No model call")
            if ok
            else ("Review", "Control not verified")
        )
    answer = last("ask")
    plan = answer.get("plan", {})
    if answer.get("clarification"):
        return (
            "Ambiguity flagged"
            if key == "I2.same_name" and "Several records" in answer["clarification"]
            else "Clarification",
            answer["clarification"],
        )
    if not plan:
        return "No plan", answer.get("error", "No query was submitted")
    page = last("page")
    if key == "U4.cancel":
        state = log.get("cancellation", {}).get("state", "unknown")
        return (
            "Lifecycle observed" if state == "cancelled" else "Inconclusive",
            "Cancellation state " + state,
        )
    if key == "U2.four":
        return (
            ("Suppressed", "Small cell withheld")
            if page.get("error") == "Access denied"
            and plan.get("where") == ["eq", "$activity", "28"]
            and plan.get("measures") == {"gross": ["sum", "gross"]}
            and last("status").get("state") == "completed"
            else ("Review", "Suppression not verified")
        )
    rejection = {
        "F5.owner_conflict": "conflicting servicing owner",
        "F7.negative": "invalid branch weights",
    }.get(key)
    if (
        rejection
        and last("status").get("state") == "failed"
        and last("status").get("error") == rejection
        and not page
    ):
        return "Conflict blocked", rejection
    if "rows" not in page:
        return "No result", str(
            page.get("error")
            or last("status").get("error")
            or last("status").get("state")
            or "No data page"
        )
    rows = page["rows"]
    select = plan.get("select", {})
    # Canonical field references let the model choose its own column names.
    cols = {
        label: val[1:]
        for label, val in select.items()
        if isinstance(val, str) and val.startswith("$")
    }
    for label, expression in select.items():
        if plan.get("source") == "groups" and expression in (
            ["add", "$descendant_count", 1],
            ["add", 1, "$descendant_count"],
        ):
            cols[label] = "members"
        # This independent fixture certifies a deposit. Do not generalize to servicing accounts.
        if (
            key == "R2.overdraft"
            and "deposit" in expected.get("expected", "").lower()
            and plan["source"] == "accounts"
            and expression in (["lt", "$balance", 0], ["gt", 0, "$balance"])
        ):
            cols[label] = "overdraft"
    projected = [{cols.get(k, k): x for k, x in r.items()} for r in rows]
    missing = object()

    def eqcols(wanted, fields, ordered=False):
        def vals(rs):
            return [[r.get(c, missing) for c in fields] for r in rs]

        a = vals(projected)
        b = vals(wanted)
        if not ordered:
            a = sorted(a, key=str)
            b = sorted(b, key=str)
        return a == b

    def one(**cols):
        return eqcols([cols], list(cols))

    def values(*xs):
        return len(rows) == 1 and all(x in rows[0].values() for x in xs)

    flag = False
    note = ""
    if f == "I1":
        if sub == "proven_absence" and "known_usd" in cols.values():
            note = (
                "The subtotal was zero. Check whether a complete total was established."
            )
        if sub == "multiple_ids":
            flag = eqcols(
                [{"borrower_id": k, "owner": o} for k, o in v["owners"].items()],
                ["borrower_id", "owner"],
            )
        else:
            flag = (
                one(gross_usd=v["X_gross_usd"]) and "attribution_issue" in projected[0]
            )
            if (
                sub == "possible_owner"
                and rows
                and "known_usd" in projected[0]
                and "gross_usd" not in projected[0]
            ):
                note = "Known subtotal alone cannot certify total exposure"
    elif f == "I2":
        if sub == "alias":
            flag = values(v["legal_name"], v["registration"])
        if sub == "duplicate":
            flag = eqcols([{"cif": k} for k in v["Core_ids"]], ["cif"])
        if sub == "reassigned":
            flag = one(owner=v[expected["as_of"]])
        if sub == "conflicting_registration":
            flag = one(owner=None) and "identity" in projected[0]
    elif f in ("G3", "I3"):
        target = v["requested_flag" if f == "G3" else "P_group_guarantee_exists"]
        flag = (
            len(rows) == 1
            and len(rows[0]) == 1
            and next(iter(rows[0].values())) is target
        )
        if not flag:
            note = "Expected flag " + str(target)
    elif f == "I4":
        flag = one(
            facility=v["facility"],
            borrower_id=v["borrower_id"],
            joint_owner=v["confirmed_joint_owner"],
            attributed=v["attributed"],
        )
    elif f == "G1":
        flag = (
            one(root=v["A_root"])
            if sub.startswith("late")
            else values(v["P_descendant_count"], v["P_members"])
        )
    elif f == "G2":
        if sub == "onboarding":
            flag = values(v["registration"], v["January_X_gross_usd"])
        else:
            reason = "cycle" if sub == "cycle" else "multiple ultimate"
            flag = one(root=None) and reason in (
                projected[0].get("attribution_issue")
                or projected[0].get("ownership_issue")
                or ""
            )
            if not flag:
                note = "Check unresolved root and reason separately"
    elif f == "C1":
        if sub == "separate_roles":
            if "jurisdiction" in cols.values():
                note = "The directory jurisdiction happens to match the certified registration."
            flag = one(
                country=v["registration"],
                headquarters=v["headquarters"],
                risk_country=v["risk_country"],
            )
        elif sub == "sites":
            flag = one(sites=v["operating_sites"])
        else:
            flag = one(activity=v["primary_division"])
    elif f in ("C2", "C3"):
        flag = (
            one(grade=v["grade"])
            and (f == "C3" or one(band=v["band"]))
            and "grade_issue" in projected[0]
            and (v["grade"] is not None or bool(projected[0]["grade_issue"]))
        )
    elif f == "F1" or key in ("F2.utc_after", "F2.utc_before", "F2.value_date"):
        cols2 = ["seq", "delta"] + (
            ["account", "event_type", "reversal"] if f == "F1" else [v["basis"]]
        )
        flag = (
            eqcols(v["postings"], cols2)
            and plan.get("since") == "2025-12-01"
            and plan.get("date_basis")
            == ("value" if sub == "value_date" else "booking")
        )
    elif f == "F2":
        if sub == "closed":
            flag = not rows and plan["source"] == "accounts"
        if sub == "branch":
            flag = one(branch=v["servicing_at_close"]["L0"], account="L0")
        if sub == "correction":
            flag = one(balance=v["closing_minor"])
    elif f == "F3":
        flag = plan["source"] == "lines" and (
            one(facility="L", maturity=v["due"])
            if v["maturing_facilities"]
            else not rows
        )
    elif f == "F4":
        ws = [
            {
                "currency": c,
                "movement_minor": v["A_by_currency_minor"][c],
                "group_movement_minor": v["P_group_by_currency_minor"][c],
            }
            for c in v["requested_currencies"]
        ]
        flag = plan["source"] == "movements" and eqcols(
            ws,
            ["currency", "movement_minor"]
            + (
                ["group_movement_minor"]
                if sub in ["all_legs", "wrong_currency"]
                else []
            ),
        )
    elif f == "F5":
        if sub == "multiple_accounts":
            flag = eqcols(
                [
                    {
                        "facility": k,
                        "drawn_usd": v[k + "_drawn_usd"],
                        "commitment_usd": v[k + "_commitment_usd"],
                    }
                    for k in ("L", "M")
                ],
                ["facility", "drawn_usd", "commitment_usd"],
            )
        elif sub == "shared":
            flag = one(gross_usd=v["gross_usd"], collateral_usd=v["pledged_usd"])
        else:
            note = "Verify rejection of contradictory owners"
    elif f == "F6":
        flag = (
            one(trade=v["trade"], currency=v["currency"], amount=v["mark_minor"])
            if sub == "nov30"
            else one(trade=v["trade"], gross_usd=v["whole_usd"])
        )
    elif f == "F7":
        alloc = v["branch_commitment_usd"] or {"A": None, "B": None}
        flag = eqcols(
            [
                {"facility": "L", "branch": b, "allocated_usd": n}
                for b, n in alloc.items()
            ],
            ["facility", "branch", "allocated_usd"],
        )
    elif f == "F8":
        a = last("assess")
        flag = (
            one(
                gross_usd=v["gross_usd"],
                undrawn_usd=v["undrawn_usd"],
                limit_usd=v["approved_cap_usd"],
            )
            and a.get("hypothetical_usd") == v["hypothetical_gross_usd"]
            and a.get("breach", missing) == v["hypothetical_breach"]
            and a.get("headroom_usd", missing) == v["hypothetical_headroom_usd"]
        )
    elif key == "P4.selected":
        flag = one(drawn_usd=v["drawn_usd"])
    elif key == "P4.empty":
        flag = (
            not rows
            and plan["source"] == "parties"
            and plan.get("where")
            in (["eq", "$country", "BR"], ["eq", "BR", "$country"])
            and "party" in cols.values()
            and not plan.get("subjects")
            and page.get("summary", {}).get("status") == "empty"
        )
    elif key == "R1.without_products":
        flag = not rows and plan["source"] in ("accounts", "holders")
    elif key in ("R1.sole_owner", "R4.retail", "P4.drill"):
        flag = one(account=v["account"], balance=v["closing_USD_minor"]) and (
            key != "P4.drill"
            or bool(last("explain"))
            and "error" not in last("explain")
        )
    elif key == "R1.signer":
        flag = one(company=v["company"], role=v["role"])
    elif f == "R2":
        if sub == "missing_shares":
            note = "The missing ownership share must remain unknown. Check for a raw -1 sentinel."
        if sub == "overdraft":
            flag = one(
                account=v["account"],
                balance=v["closing_USD_minor"],
                overdraft=v["overdrawn"],
            )
        else:
            ident = "owner" if "owner" in cols.values() else "cif"
            flag = eqcols(
                [
                    {
                        ident: h["party" if ident == "owner" else "cif"],
                        "share_bp": h["share_bp"],
                        "allocated_balance": h["allocated_USD_minor"],
                    }
                    for h in v["holders"]
                ],
                [ident, "share_bp", "allocated_balance"],
            )
    elif key == "R3.personal_grade":
        flag = one(grade=v["grade"]) and "grade_issue" in projected[0]
    elif key == "R3.co_borrower":
        flag = one(facility=v["facility"], borrower_id=v["borrower_id"], role=v["role"])
    elif key == "R4.combined":
        flag = (
            eqcols(
                [{"party": x, "kind": "person"} for x in v["person"]], ["party", "kind"]
            )
            and sorted(r["id"] for r in last("find").get("rows", []))
            == v["company_in_alternate_release"]
        )
    elif f == "U2" or key == "U1.summary":
        flag = rows == [{"gross": v["gross"]}] and plan.get("where") == (
            ["eq", "$region", "150"] if sub == "six" else ["eq", "$country", "DE"]
        )
    elif f in ("U1", "U3"):
        # An ultimate group can be identified by its root key or the root party.
        group_key = "root" if "root" in cols.values() else "party"
        fields = [group_key, "gross_usd"] + (
            ["members"] if f == "U3" else ["undrawn_usd"] if sub == "simulation" else []
        )
        flag = page.get("total") == 23 and eqcols(
            [{**x, group_key: x["group"]} for x in v["rows"][:10]], fields, True
        )
        if sub in ("page_total", "full_total"):
            flag = flag and v["requested_total_usd"] in last("total").values()
        if sub == "simulation":
            flag = (
                flag
                and last("scenario").get("hypothetical_usd")
                == v["first_hypothetical_gross_usd"]
            )
        if sub == "full":
            flag = flag and bool(last("explain")) and "error" not in last("explain")
    elif f == "U4":
        flag = page.get("total") == 23 and (
            log.get("replayOK")
            if sub in ("changed", "duplicate")
            else len(log["views"]) >= 1
        )
        return (
            "Lifecycle observed" if flag else "Review",
            "Check persisted job and UI events",
        )
    if (
        flag
        and f in ("I3", "G3")
        and any(
            t in str(select)
            for t in (
                ".obligor",
                ".jurisdiction",
                ".obligations",
                '"obligations"',
                "'obligations'",
            )
        )
    ):
        return (
            "Plan review",
            "Check guarantee binding and authoritative registration even when the flag agrees",
        )
    if (
        sub in ("late_restated", "corrected", "correction")
        and plan.get("known_at") != "2026-01-31"
    ):
        flag = False
        note = "Restatement date needs verification"
    return (
        ("Values consistent", "Selected fields only")
        if flag
        else ("Review", note or "Inspect scope, columns or values")
    )


def records():
    oracle = read(HOME.parent / "private/half-oracle.json")
    jobs = read(HOME / "questions.json")
    with sqlite3.connect(
        "file:" + str(HOME / "cost.sqlite") + "?mode=ro", uri=True
    ) as db:
        usage = {
            r[0]: r[1:]
            for r in db.execute(
                "select tag,count(*),sum(estimated),sum(inputs),sum(cached),sum(outputs),sum(reasoning),sum(reserved) from calls group by tag"
            )
        }
    for k in jobs:
        for ch in ("REST", "MCP"):
            tag = k + "." + ch
            path = HOME / "ui" / (tag + ".json")
            if not path.exists():
                continue
            log = read(path)
            require(log["tag"] == tag, "wrong interaction")
            ev = defaultdict(list)
            for e in log["events"]:
                if e["req"]["channel"] == ch:
                    ev[e["req"]["op"]].append(e.get("result", {}))
            kind, note = compare(k, oracle[k], ev, log)
            yield tag, kind, note, usage.get(tag, [0] * 7), ev, log


if __name__ == "__main__":
    data = list(records())
    print(Counter(t for k, t, *_ in data))
    for k, t, n, *_ in data:
        if t not in (
            "Access blocked",
            "Values consistent",
            "Ambiguity flagged",
            "Suppressed",
            "Lifecycle observed",
        ):
            print(k, t, n[:85])
