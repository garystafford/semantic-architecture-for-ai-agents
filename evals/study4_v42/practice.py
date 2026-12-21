"""Private native evidence for the bank-wide, unscored review. No model or study measures."""

from collections import defaultdict
import os
from .contract import Analyst, TODAY, OUT, Halt, dump, filehash
from .schema import SOURCE, physical
from .queries import compile_read
from .sources import Native, identity


def select(db):
    def rows(t, where=""):
        q = {"source": SOURCE[t]}
        if SOURCE[t] == "kyc":
            q.update(collection=physical(t), filter={})
        else:
            q.update(sql="SELECT * FROM " + physical(t) + where)
        return db.read(compile_read(Analyst(), q))

    roots = {p["_id"] for p in rows("parties") if p["is_parent"]}
    if len(roots) != 25000:
        raise Halt("scope")
    edges = defaultdict(list)
    for e in rows("ownership"):
        if e["right"] == "control" and e["valid_from"] <= TODAY <= (
            e["valid_until"] or "9999"
        ):
            edges[e["holder"]].append((e["investee"], e["_id"]))
    owner = {}
    deep = {}
    for root in sorted(roots):
        todo = [(root, [])]
        while todo:
            k, path = todo.pop()
            if k in owner:
                if owner[k] != root:
                    raise Halt("competing owners")
                continue
            owner[k] = root
            if len(path) > 1:
                deep[root] = path
            todo.extend((child, [*path, key]) for child, key in edges[k])
    matched = {}
    uncertain = defaultdict(set)
    for r in identity():
        k = owner.get(r["kyc"])
        if k:
            key = r["directory"], r["local_id"]
            if r["status"] == "matched":
                matched[key] = k
            elif r["status"] == "concern":
                uncertain[key].add(k)
    issues = {}

    def party(directory, key):
        for root in uncertain[directory, key]:
            issues[root] = (directory, key)
        return matched.get((directory, key))

    accounts = defaultdict(list)
    for a in rows("accounts"):
        root = party("customers", a["cif"])
        if root:
            accounts[root, a["loan_ref"]].append((a["account"], a["closing_minor"]))
    multi = {}
    for line in rows("lines"):
        root = party("borrowers", line["borrower_id"])
        if not root:
            continue
        items = accounts.get((root, line["servicing_ref"]), [])
        if len(items) > 1 and 0 < sum(x[1] for x in items) < line["committed_minor"]:
            multi[root] = {"line": line["line_id"], "accounts": [x[0] for x in items]}
    del accounts
    issued = {}
    for g in rows("sureties"):
        if str(g["expires"]) >= TODAY and g["face_minor"] > 0:
            issued[party("borrowers", g["obligor"])] = g["guarantee_id"]
    fx = {
        r["ccy"]
        for r in rows("fx")
        if str(r["rate_date"]) == TODAY and r["usd_per_10000"] > 0
    }
    marks = {}
    for m in rows("marks", " WHERE mark_date='" + TODAY + "'"):
        root = party("counterparties", m["cp_id"])
        if m["ccy"] != "USD" and m["ccy"] in fx and m["exposure_minor"] > 0:
            marks[root] = (m["trade_id"], m["ccy"], TODAY)
    risk = {}
    for l in rows("ceilings"):
        if str(l["valid_from"]) <= TODAY <= str(l["valid_until"]):
            risk[party("subjects", l["subject_id"])] = l["policy_id"]
    ok = set(deep) & set(multi) & set(issued) & set(marks) & set(risk) - set(issues)
    if not ok or not issues:
        raise Halt("practice criteria unavailable")
    k = min(ok)
    j = min(issues)
    return dict(
        scope=len(roots),
        as_of=TODAY,
        positive=k,
        kyc=deep[k],
        core=multi[k]["accounts"],
        lending=[multi[k]["line"], issued[k]],
        trading=marks[k],
        risk=risk[k],
        review=j,
        concern=issues[j],
        snapshot=filehash(OUT / "extension-digests.json"),
    )


if __name__ == "__main__":
    os.umask(0o077)
    with Native() as db:
        private = select(db)
    path = OUT / "practice-witnesses.json"
    with path.open("x") as stream:
        stream.write(dump(private))
    print(
        "Verified full scope, five-source witness and distinct identity exception.",
        filehash(path),
    )
