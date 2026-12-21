"""Phase 1.1 identity controls. This module has no access to the evaluator."""

from collections import Counter, defaultdict
from datetime import date
import json
from .schema import AS_OF
from .resolve import canonical, clean

DAY = str(AS_OF)


def evidence(case, candidate, master):
    """ER2/ER7 continuity with a fresh document check and two unique identifiers."""
    events = case["events"]
    if len(events) != 2 or [e["action"] for e in events] != [
        "onboarding",
        "document_check",
    ]:
        return False
    first, last = events
    if (
        not case["incorporated"]
        <= case["opened"]
        == first["date"]
        < last["date"]
        <= DAY
    ):
        return False
    if (AS_OF - date.fromisoformat(last["date"])).days > 365:
        return False
    cc, names, reg, tax, _, formed, _ = master.master[candidate]
    return (
        cc == case["jurisdiction"]
        and formed == case["incorporated"]
        and canonical(case["legal_name"]) in names
        and reg
        and tax
        and clean(first["registration"]) == clean(last["registration"]) == reg
        and clean(last["tax"]) == tax
        and master.blocks.get(("registration", (cc, reg))) == {candidate}
        and master.blocks.get(("tax", tax)) == {candidate}
    )


def loan_neighbors(db):
    contracts = {}
    for row in db.read("lines"):
        ref = row["servicing_ref"]
        if not ref or ref in contracts:
            raise ValueError("Non-unique servicing reference")
        contracts[ref] = (row["borrower_id"], row["currency"])
    paths = defaultdict(set)
    for row in db.read("accounts"):
        borrower, currency = contracts[row["loan_ref"]]
        if row["ccy"] != currency:
            raise ValueError("Servicing currency mismatch")
        a, b = ("customers", row["cif"]), ("borrowers", borrower)
        paths[a].add(b)
        paths[b].add(a)
    return paths


def eligible(reason, ranked):
    if (
        reason not in {"insufficient_support", "stale_without_identifier"}
        or not ranked
        or ranked[0]["conflicts"]
    ):
        return False
    if len(ranked) == 1:
        return True
    # A speculative rename cannot override two unique, verified identifiers.
    # Require exact contextual evidence on the top candidate. A competing
    # exact/near name, identifier, or conflicting record vetoes the promotion.
    top = ranked[0]
    return (
        reason == "stale_without_identifier"
        and {"name_or_alias", "city", "incorporation"} <= set(top["signals"])
        and all(
            not alt["conflicts"]
            and "possible_rename" in alt["signals"]
            and set(alt["signals"])
            <= {"possible_rename", "city", "postal", "incorporation"}
            and top["score"] - alt["score"] >= 15
            for alt in ranked[1:]
        )
    )


def check_queue(index):
    """A concern must belong to a currently unresolved identity, for every candidate."""
    if index.execute(
        """SELECT 1 FROM concerns c LEFT JOIN decisions d USING(directory,local_id)
         WHERE d.status IS NULL OR d.status!='review' LIMIT 1"""
    ).fetchone():
        raise ValueError("Stale candidate on the review queue")
    expected = {
        (t, i, r["kyc"])
        for t, i, raw in index.execute(
            "SELECT directory,local_id,candidates FROM decisions WHERE status='review'"
        )
        for r in json.loads(raw)
    }
    actual = index.execute("SELECT directory,local_id,kyc FROM concerns").fetchall()
    if set(actual) != expected or len(actual) != len(expected):
        raise ValueError("Review candidate coverage mismatch")


def apply_history(db, index, resolver, expected):
    files = db.kyc[db.prefix + "identity_history"]
    if files.count_documents({}) != expected:
        raise ValueError("Identity history missing or changed")
    anchors = {
        (t, i): k
        for t, i, k in index.execute(
            "SELECT directory,local_id,kyc FROM decisions WHERE reason='corroborated_identifier' AND status='matched' AND directory IN ('borrowers','customers')"
        )
    }
    paths = loan_neighbors(db)
    pending = {}
    for t, i, reason, raw in index.execute(
        "SELECT directory,local_id,reason,candidates FROM decisions WHERE status='review'"
    ):
        ranked = json.loads(raw)
        if not eligible(reason, ranked):
            continue
        pending[t + ":" + i] = (t, i, ranked)
    index.execute("CREATE INDEX concern_source ON concerns(directory,local_id)")
    counts = Counter()
    for case in files.find({"_id": {"$in": list(pending)}}):
        t, i, ranked = pending[case["_id"]]
        top = ranked[0]
        k = top["kyc"]
        if not evidence(case, k, resolver):
            continue
        neighbors = paths.get((t, i))
        if neighbors and any(anchors.get(peer, k) != k for peer in neighbors):
            continue
        # Only original, strong anchors can supply additional loan corroboration.
        contract = neighbors and all(anchors.get(peer) == k for peer in neighbors)
        reason = "verified_history_and_contract" if contract else "verified_history"
        top["signals"].extend(["onboarding", "document_check"])
        if contract:
            top["signals"].append("servicing_contract")
        top["case_file"] = case["_id"]
        top["checked_on"] = case["events"][-1]["date"]
        index.execute(
            "UPDATE decisions SET status='matched',kyc=?,reason=?,candidates=? WHERE directory=? AND local_id=?",
            (k, reason, json.dumps(ranked), t, i),
        )
        index.execute("DELETE FROM concerns WHERE directory=? AND local_id=?", (t, i))
        counts[reason] += 1
    check_queue(index)
    index.execute(
        "CREATE TABLE policy (profile TEXT PRIMARY KEY,snapshot TEXT,revision INTEGER)"
    )
    index.execute("INSERT INTO policy VALUES ('phase11-v1',?,3)", (db.name,))
    return dict(counts)


def separate_reviews(db, concerns):
    """ER5. A pending record stays in the queue. Check its live product references."""
    ids = defaultdict(set)
    for r in concerns:
        ids[r["directory"]].add(r["local_id"])
    blocking = set()
    for directory, table, field in [
        ("customers", "accounts", "cif"),
        ("borrowers", "lines", "borrower_id"),
        ("borrowers", "sureties", "obligor"),
        ("counterparties", "marks", "cp_id"),
        ("subjects", "ceilings", "subject_id"),
        ("subjects", "ratings", "subject_id"),
    ]:
        if not ids[directory]:
            continue
        for row in db.read(table, field, ids[directory]):
            if table == "sureties" and row["expires"] < DAY:
                continue
            if (
                table == "ceilings"
                and not row["valid_from"] <= DAY <= row["valid_until"]
            ):
                continue
            if table == "ratings" and row["effective"] > DAY:
                continue
            blocking.add((directory, row[field]))
    issues, advisories = [], []
    for item in concerns:
        key = (item["directory"], item["local_id"])
        (issues if key in blocking else advisories).append(item)
    return issues, advisories
