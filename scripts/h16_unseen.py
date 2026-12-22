"""Independent reviewer-specified sampling and answer key. Never mounted by the service."""

import hashlib
import os
import sys
from collections import Counter, defaultdict

from hc16.contract import FIELDS, canonical, require
from hc16.native import Reader, root
from scripts.h16_proof import exact, inside

day = "2025-12-31"


def select(name, folder, exclusions):
    folder.mkdir(exist_ok=False)
    (folder / "prior.json").write_text(canonical(sorted(exclusions)))
    with Reader(name).open() as db:
        candidates = []
        for num in sorted(map(int, db.manifest["parts"])):
            rows = db.read_part(num, ["parties", "edges"])
            dependents = {
                r["investee"]
                for r in rows["edges"]
                if r["right"] == "control" and inside(r, day)
            }
            for p in rows["parties"]:
                key = p["party"]
                if key in exclusions or not inside(p, day) or key in dependents:
                    continue
                candidates.append(
                    (
                        hashlib.sha256(
                            ("hc16-r2-review-v1|" + key).encode()
                        ).hexdigest(),
                        key,
                        num,
                    )
                )
        rates = {
            r["currency"]: r["rate"]
            for r in db.read_part(0, ["fx"])["fx"]
            if r["valued"] == day
        }
        evidence = {}
        for priority, key, num in sorted(candidates):
            rows = db.read_part(num, FIELDS)
            members = {key}
            while True:
                nxt = members | {
                    r["investee"]
                    for r in rows["edges"]
                    if r["holder"] in members
                    and r["right"] == "control"
                    and inside(r, day)
                }
                if nxt == members:
                    break
                members = nxt
            if len(members) < 2 or members & exclusions:
                continue
            names = {p["party"]: p["legal_name"] for p in rows["parties"]}
            regs = {
                p["registration"]: p["party"]
                for p in rows["parties"]
                if p["party"] in members
            }
            keys = {}
            ambiguous = False
            for t, i, f in [
                ("customers", "cif", "company_no"),
                ("borrowers", "borrower_id", "registry_no"),
                ("counterparties", "cp_id", "incorp_ref"),
            ]:
                for r in rows[t]:
                    if not inside(r, day):
                        continue
                    if r[f] in regs:
                        keys[r[i]] = regs[r[f]]
                    elif not r[f] and (
                        not r["bounds"]
                        or any(v in regs for v in r["bounds"].split(","))
                    ):
                        ambiguous = True
            if ambiguous:
                continue
            money = defaultdict(Counter)
            accounts = defaultdict(list)
            for a in rows["accounts"]:
                accounts[a["bridge"]].append(a)
            balances = {
                s["account"]: s["balance"]
                for s in rows["statements"]
                if s["close_day"] == day
            }
            exposures = {}
            for f in rows["lines"]:
                if not inside(f, day) or f["borrower_id"] not in keys:
                    continue
                party = keys[f["borrower_id"]]
                c = f["currency"]
                legs = accounts[f["bridge"]]
                assert all(keys[x["cif"]] == party and x["currency"] == c for x in legs)
                for a in legs:
                    exposures[a["account"]] = (party, c)
                committed = exact(f["committed"], rates[c])
                drawn = exact(sum(balances[a["account"]] for a in legs), rates[c])
                money[party].update(
                    {
                        "gross": committed,
                        "drawn": drawn,
                        "undrawn": committed - drawn,
                        "contracts": 1,
                    }
                )
            for g in rows["sureties"]:
                if (
                    g["obligor"] in keys
                    and g["expires"] >= day
                    and g["recorded"][:10] <= day
                ):
                    money[keys[g["obligor"]]]["gross"] += exact(
                        g["face"], rates[g["currency"]]
                    )
            cp = {
                t["trade"]: keys[t["cp_id"]]
                for t in rows["trades"]
                if t["cp_id"] in keys
            }
            for t in rows["marks"]:
                if t["trade"] in cp and t["valued"] == day:
                    money[cp[t["trade"]]]["gross"] += exact(
                        t["amount"], rates[t["currency"]]
                    )
            group = sum(money.values(), Counter())
            parent = money[key]
            if (
                "q1" not in evidence
                and group["contracts"] >= 2
                and group["drawn"]
                and group["undrawn"]
                and parent["gross"]
            ):

                def ratio(r):
                    return 100 * (r["gross"] - 0.5 * r["undrawn"]) / r["gross"]

                if ratio(parent) != ratio(group):
                    evidence["q1"] = {
                        "party": key,
                        "name": names[key],
                        "scope": group,
                        "own": parent,
                        "ratio": ratio(group),
                        "delta": ratio(parent) - ratio(group),
                    }
                    exclusions.update(members)
                    continue
            if "q2" not in evidence:
                by = defaultdict(list)
                for p in rows["postings"]:
                    if p["account"] in exposures and p["booked"][:7] == "2025-12":
                        by[exposures[p["account"]]].append(p)
                for (k, c), events in sorted(by.items()):
                    if k == key:
                        continue
                    amt = [v["delta"] for v in events]
                    net = sum(
                        v["delta"]
                        for (_, cur), es in by.items()
                        if cur == c
                        for v in es
                    )
                    if min(amt) < 0 < max(amt) and net != sum(amt):
                        evidence["q2"] = {
                            "party": k,
                            "name": names[k],
                            "currency": c,
                            "parent": key,
                            "count": len(events),
                            "net": sum(amt),
                            "positive": sum(v for v in amt if v > 0),
                            "negative": sum(v for v in amt if v < 0),
                            "group_net": net,
                            "ties": [
                                (v["booked"], v["delta"])
                                for v in events
                                if v["delta"] == min(amt)
                            ],
                        }
                        exclusions.update(members)
                        break
            if len(evidence) == 2:
                break
        require(len(evidence) == 2, "sampling incomplete")
        (folder / "expected.json").write_text(canonical(evidence))
        (folder / "inventory.json").write_text(canonical(db.audit))
        print("Frozen independent source references", len(evidence))


if __name__ == "__main__":
    import re

    os.umask(0o077)
    name = sys.argv[1]
    excluded = set()
    for pattern in [
        "validation-*/*.json",
        "host/*.json",
        "checks-*/*.json",
        "private/" + name + "/movement-checks.json",
    ]:
        for path in root().glob(pattern):
            excluded.update(re.findall("P[a-f0-9]{16}", path.read_text()))
    select(name, root() / sys.argv[2], excluded)
