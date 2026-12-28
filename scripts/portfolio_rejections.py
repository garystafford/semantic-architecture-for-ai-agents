"""Negative publication tests using native data read from the issued corporate bank."""

import asyncio
import os
import sys
from collections import Counter
from pathlib import Path

from harbor.contract import FIELDS, digest
from harbor.native import Reader, fingerprint, root, verify_inventory
from scripts.credit_controls import read, save
from scripts.source_proof import Proof
from scripts.publish_graph import ReplayedPacket, verify
from scripts.portfolio_controls import BANK, DAY


def damage(k, original):
    a = {t: list(rows) for t, rows in original.items()}

    def edit(t, i=0, **changes):
        a[t][i] = dict(a[t][i], **changes)

    p = a["postings"]
    if k == "P1.account_missing":
        a["accounts"].pop()
    elif k == "P1.review_missing":
        a["ratings"].pop()
    elif k == "P1.absent_packet":
        a["roles"] = None
    elif k == "P1.truncated":
        p.pop()
    elif k == "P2.substitution":
        edit("postings", account="substitute")
    elif k == "P2.offset_change":
        i = next(
            j
            for j, x in enumerate(p)
            if x["account"] == p[0]["account"] and x["seq"] != p[0]["seq"]
        )
        edit("postings", delta=p[0]["delta"] + 10)
        edit("postings", i, delta=p[i]["delta"] - 10)
    elif k == "P2.date_change":
        edit("postings", booked="2026-01-21T01:00:00Z")
    elif k == "P3.graph_drift":
        edit(
            "edges",
            holder=next(
                x["party"]
                for x in a["parties"]
                if x["party"] != a["edges"][0]["holder"]
            ),
        )
    elif k == "P3.identity_drift":
        edit(
            "customers",
            company_no=next(
                x["registration"]
                for x in a["parties"]
                if x["registration"] != a["customers"][0]["company_no"]
            ),
        )
    elif k == "P3.replay":
        p.append(p[0].copy())
    elif k == "P3.conflict":
        p.append(dict(p[0], delta=p[0]["delta"] + 1))
    elif k == "P3.policy_drift":
        edit("limits", cap=a["limits"][0]["cap"] + 1)
    elif k == "P3.rate_drift":
        edit("fx", rate=a["fx"][0]["rate"] + 1)
    elif k == "F1.gap":
        p.pop(0)
    elif k == "F5.currency_conflict":
        edit(
            "accounts",
            currency="EUR" if a["accounts"][0]["currency"] != "EUR" else "USD",
        )
    elif k == "F6.duplicate":
        a["marks"].append(dict(a["marks"][0], amount=a["marks"][0]["amount"] + 1))
    elif k.startswith("F7."):
        w = a["weights"]
        counts = Counter(x["facility"] for x in w)
        i = next(i for i, r in enumerate(w) if counts[r["facility"]] > 1)
        if k == "F7.incomplete":
            w.pop(i)
        elif k == "F7.invalid_total":
            edit("weights", i, weight_bp=w[i]["weight_bp"] - 1)
        else:
            w.append(dict(w[i], event="additional", weight_bp=1))
            edit("weights", i, weight_bp=w[i]["weight_bp"] - 1)
    elif k == "I3.inconsistent":
        a["borrowers"].append(dict(a["borrowers"][0], registry_no="different"))
    elif k == "I4.broken_reference":
        edit("lines", borrower_id="absent")
    else:
        raise KeyError(k)
    return a


async def run(out):
    from demo.analyst import Client

    out.mkdir(parents=True)
    questions = read(root() / "full3/questions.json")
    index = read(root() / "full3/index.json")
    with Reader(BANK).open() as reader:
        data = reader.read_part(0, FIELDS)
        issued = reader.manifest["parts"]["0"]
    verify(data, issued=issued)
    Proof("original", {}).observe(data)
    for k, q in questions.items():
        if q["release"]:
            continue
        changed = damage(k, data)
        checks = {
            t: (
                fingerprint([tuple(r[f] for f in FIELDS[t]) for r in rows])
                if rows is not None
                else None
            )
            for t, rows in changed.items()
            if rows != data[t]
        }
        assert len(checks) == 1 and all(
            issued[t] != control for t, control in checks.items()
        )
        (table,) = checks
        try:
            verify_inventory(table, checks[table], issued[table])
        except ValueError as exc:
            mismatch = str(exc)
            assert mismatch == "source inventory mismatch " + table
        else:
            raise AssertionError("Unverified source change " + k)
        failure = None
        receipt = None
        try:
            verify(changed, issued=issued)
            Proof("quarantine", {}).observe(changed)
        except ReplayedPacket as exc:
            failure = str(exc)
            receipt = exc.receipt
        except ValueError as exc:
            failure = str(exc)
        wanted = index[k]["rejection"]
        if k == "P2.substitution":
            wanted = "posting references missing account"
        valid = bool(
            failure == wanted
            or k in ("P2.date_change", "P2.offset_change", "P1.truncated")
            and failure in ("sequence", "statement")
        )
        if k.startswith("P"):
            valid &= list(checks) == index[k]["control_mismatches"]
        if k == "P3.replay":
            valid &= receipt is not None and receipt["additional_contributions"] == 0
        release = "h16x" + digest(checks)[:10]
        for ch in ("REST", "MCP"):
            c = Client(q["role"], channel=ch)
            info = await c.call("discover")
            denied = await c.call("find", name=release, as_of=DAY, kind="parties", q="")
            passed = (
                valid
                and BANK in info["releases"]
                and release not in info["releases"]
                and denied == {"error": "Access denied"}
            )
            save(
                out / (k + "." + ch + ".json"),
                {
                    "passed": passed,
                    "case": k,
                    "channel": ch,
                    "manifest": info["release_id"],
                    "bank": BANK,
                    "issued": {t: issued[t] for t in checks},
                    "changed": checks,
                    "inventory_error": mismatch,
                    "reason": failure or mismatch,
                    "receipt": receipt,
                    "trace": c.trace,
                },
            )
            print(k, ch, failure, "passed" if passed else "failed", flush=True)
    assert len(list(out.glob("*.json"))) == 42 and all(
        read(p)["passed"] for p in out.glob("*.json")
    )


if __name__ == "__main__":
    os.umask(0o077)
    asyncio.run(run(Path(sys.argv[1])))
