"""Offline comparison of complete analyst receipts with source-side expectations."""

import gzip
import json
import sys
from collections import Counter
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from scripts.portfolio_controls import DAY, read, root
from scripts.portfolio_variants import anchor, factor, variant


def rounded(n, d=1):
    return int((Decimal(n) / Decimal(d)).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def same(actual, expected):
    assert len(actual) == len(expected), ("row count", len(actual), len(expected))
    if expected:
        fields = sorted(expected[0])

        def bag(rows):
            return Counter(
                tuple(str(r[k]) if isinstance(r[k], list) else r[k] for k in fields)
                for r in rows
            )

        a, b = map(bag, (actual, expected))
        assert a == b, (fields, list((a - b).keys())[:2], list((b - a).keys())[:2])


def check_projection(a, gross, unused, cap):
    change = rounded(unused, 10)
    projected = gross - change
    sim = "scenario" in a["request"]["ops"]
    r = a["scenario" if sim else "assess"]
    assert r["read_only"] and (
        r["booked_usd"],
        r["undrawn_usd"],
        r["reduction_usd"],
        r["hypothetical_usd"],
    ) == (gross, unused, change, projected)
    if sim:
        assert not set(r) & {
            "limit_usd",
            "headroom_usd",
            "excess_usd",
            "decision",
            "breach",
        }
        assert a["decision_denied"] == {"error": "Access denied"}
    else:
        assert r["limit_usd"] == cap
        assert r["breach"] == (projected > cap if cap is not None else None)
        assert r["headroom_usd"] == (cap - projected if cap is not None else None)
        assert r["excess_usd"] == (max(projected - cap, 0) if cap is not None else None)


def canonical_row(k, plan, row):
    out = {}
    for label, expr in plan["select"].items():
        if isinstance(expr, str) and expr.startswith("$"):
            name = expr[1:]
        elif k.startswith(("I3.", "G3.")):
            name = "flag"
        elif k.startswith("G1.") and expr[0] == "count":
            name = "members"
        elif k.startswith(("I1.", "P4.")) and expr[0] == "count":
            name = "count"
        elif k == "F5.haircut":
            name = "stressed_collateral_usd"
        elif k == "G1.no_products":
            name = "group_gross_usd"
        else:
            raise ValueError((k, expr))
        val = row[label]
        if name == "group_gross_usd" and isinstance(val, list):
            (val,) = val
        out[name] = val
    return out


def edge_expected(k, ch, a):
    # Preserve independently reviewed structural labels. Reprice every changed
    # quantity from the new terms, with rounding at the original calculation grain.
    h = root() / "full3"
    f = h / "audit" / (k + "." + ch + ".json.gz")
    repair = h.parent / "repair2" / "audit" / f.name
    with gzip.open(repair if repair.is_file() else f) as handle:
        old = json.load(handle)
    assert old["state"] == "completed"
    baseline = json.loads(old["plan"])
    p = a["ask"]["plan"]
    assert p["source"] == baseline["source"], (p["source"], baseline["source"])
    for field in ("known_at", "membership_at", "date_basis"):
        assert p.get(field) == baseline.get(field), (
            field,
            p.get(field),
            baseline.get(field),
        )
    if p["source"] in ("postings", "movements"):
        assert p["since"] == "2025-12-01"
    if k == "C1.mixed_business":
        assert p["subject_scope"] == "group_members"
    keys = [canonical_row(k, baseline, r) for r in old["result"]["rows"]]
    mult = factor(k)
    new, d, _ = variant(k, published=True)
    assert new == a["request"]["release"]
    parent = anchor(k)[0]
    for r in keys:
        for field, val in list(r.items()):
            if val is None:
                continue
            if (
                field
                in (
                    "party",
                    "owner",
                    "joint_owner",
                    "root",
                    "reporting_root",
                    "historical_root",
                )
                and val == "P"
                and not k.startswith("R")
            ):
                r[field] = parent[0]
            if field in (
                "balance",
                "delta",
                "allocated_balance",
                "movement_minor",
                "group_movement_minor",
                "amount",
                "drawn_usd",
                "commitment_usd",
                "collateral_usd",
                "stressed_collateral_usd",
                "limit_usd",
                "undrawn_usd",
                "gross_usd",
                "group_gross_usd",
            ):
                r[field] = val * mult
        if k == "R1.signer":
            r["company"] = "external:" + parent[0]
        if k == "P4.selected":
            r["drawn_usd"] = rounded(
                sum(x["balance"] for x in d["statements"] if x["close_day"] == DAY), 100
            )
        if k.startswith("F7.") and r["allocated_usd"] is not None:
            committed = rounded(d["lines"][0]["committed"], 100)
            per_leg = rounded(d["accounts"][0]["opening"], 100)
            unused = committed - 2 * per_leg
            first = (unused + 1) // 2 if k == "F7.residual" else rounded(7 * unused, 10)
            r["allocated_usd"] = per_leg + (
                first if r["branch"] == "A" else unused - first
            )
        if k == "F8.equality":
            r["limit_usd"] = d["limits"][0]["cap"]
        if k.startswith("F6.") and ("gross_usd" in r or "usd" in r):
            day = r.get("valued", a["request"]["day"])
            cutoff = "2026-01-31" if k == "F6.corrected" else a["request"]["day"]
            marks = sorted(
                (
                    m
                    for m in d["marks"]
                    if m["valued"] == day and m["recorded"][:10] <= cutoff
                ),
                key=lambda m: m["recorded"],
            )
            prices = [
                x["rate"]
                for x in d["fx"]
                if marks
                and x["currency"] == marks[-1]["currency"]
                and x["valued"] == day
            ]
            r["gross_usd" if "gross_usd" in r else "usd"] = (
                rounded(marks[-1]["amount"] * prices[0], 1000000) if prices else None
            )
    if k.startswith("F8."):
        check_projection(a, 115 * mult, 15 * mult, keys[0].get("limit_usd"))
    if k == "R4.combined":
        assert a["other_population"]["rows"] and all(
            r["source"] == "parties" for r in a["other_population"]["rows"]
        )
    return keys


def grade(a, trace, mode):
    k = a["case"]
    assert "failure" not in a, a.get("failure", "")[-120:]
    ask = a["ask"]
    q = a["request"]
    assert (
        trace["request"]["question"] == q["question"]
        and trace["request"]["day"] == q["day"]
    )
    assert (
        trace["request"]["release"] == q["release"] and trace["channel"] == a["channel"]
    )
    assert trace["display"] == ask
    assert trace["raw_model_outputs"] and all(
        isinstance(json.loads(r), dict) for r in trace["raw_model_outputs"]
    )
    calls = trace["trace"]
    assert all(x["channel"] == a["channel"] for x in calls)
    assert (
        calls[0]["operation"] == "discover"
        and calls[0]["response"]["release_id"] == a["manifest"]
    )
    queries = [t for t in calls if t["operation"] == "query"]
    if k in ("I2.same_name", "R1.near_name", "R4.same_name", "P4.nonmatch"):
        finds = [t for t in calls if t["operation"] == "find"]
        assert len(finds) == 1 and not queries, ask
        count = len(finds[0]["response"]["rows"])
        assert count == 0 if k == "P4.nonmatch" else count > 1
        assert ("No visible match" if not count else "Several records") in ask[
            "clarification"
        ]
        return "clarified"
    assert "ticket" in ask, ask
    assert [v["response"].get("ticket") for v in queries] == [ask["ticket"]]
    assert ask["plan"]["release"] == q["release"] and ask["plan"]["as_of"] == q["day"]
    assert (
        set(ask["plan"]["subjects"]) == set(q["subjects"])
        or "alias" in k
        and ask["lookup"]
    )
    if mode == "boundary" and k in ("F5.owner_conflict", "F7.negative"):
        assert a["state"]["state"] == "failed" and a["state"]["error"] == (
            "invalid branch weights"
            if k == "F7.negative"
            else "conflicting servicing owner"
        )
        assert "rows" not in a
        return "withheld"
    assert "rows" in a, a.get("state")
    coverage = a["summary"]
    assert (
        coverage["completion"] == "verified"
        and coverage["release"] == q["release"]
        and coverage["sources"]
    )
    if "explain" in q["ops"]:
        assert (
            a["explain"]["source_keys"]
            and a["explain"]["coverage"]["release"] == q["release"]
        )
    if mode == "boundary":
        expected = edge_expected(k, a["channel"], a)
    else:
        from scripts.portfolio_reference import direct

        expected = direct(k, a)
    actual = [canonical_row(k, ask["plan"], r) for r in a["rows"]]
    same(actual, expected)
    return "matched"


def inspect(folder, mode):
    records = {
        x["interaction"]: x
        for f in (folder / "host").glob("*.json")
        if (x := read(f))["action"] == "ask"
    }
    for f in sorted(folder.glob("*.*.*.json")):
        a = read(f)
        try:
            status = grade(a, records[a["interaction"]], mode)
            yield f.stem, status, None
        except Exception as exc:  # noqa: BLE001 - every grading error is a failed case
            import traceback

            yield (
                f.stem,
                "failed",
                f"{type(exc).__name__} {str(exc)[:125]} at {traceback.extract_tb(exc.__traceback__)[-1].lineno}",
            )


if __name__ == "__main__":
    verdict = {}
    for folder in sys.argv[2:]:
        for key, state, reason in inspect(Path(folder), sys.argv[1]):
            verdict[key] = (state, reason)
    for key, (state, why) in verdict.items():
        if why:
            print(key, why)
    print(Counter(state for state, why in verdict.values()))
