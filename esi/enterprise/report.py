"""Project resolved, point-in-time records into the existing RDF and exposure engine."""

import json
import re
from collections import defaultdict
from contextlib import closing
from datetime import date
from urllib.parse import unquote

from rdflib import RDF

from ..semantic import E, SemanticBank, node
from .resolve import open_index
from .schema import AS_OF
from .store import SOURCE, Snapshot

DAY = str(AS_OF)


def active(r):
    return r["valid_from"] <= DAY and (not r["valid_until"] or DAY <= r["valid_until"])


def ownership(db, root):
    members = {root}
    frontier = members.copy()
    edges = []
    expired = []
    while frontier:
        children = set()
        for r in db.read("ownership", "holder", frontier):
            if not active(r):
                expired.append(r)
                continue
            if r["right"] == "control":
                children.add(r["investee"])
            edges.append(r)
        frontier = children - members
        members.update(frontier)
    ids = members | {r["investee"] for r in edges}
    parties = {r["_id"]: r for r in db.read("parties", "_id", ids)}
    if set(parties) != ids:
        raise ValueError("Unknown company in control structure")
    return parties, edges, members, expired


def decisions(db, members):
    mapping = defaultdict(dict)
    trace = []
    concerns = []
    with closing(open_index(db)) as index:
        if (db.folder / "manifest.json").exists() and json.loads(
            (db.folder / "manifest.json").read_text()
        ).get("profile") == "phase11-v1":
            if index.execute("SELECT * FROM policy").fetchall() != [
                ("phase11-v1", db.name, 3)
            ]:
                raise ValueError("Identity index and snapshot differ")
        for k in sorted(members):
            for t, ident, reason, ranked in index.execute(
                "SELECT directory,local_id,reason,candidates FROM decisions WHERE kyc=? ORDER BY directory,local_id",
                (k,),
            ):
                mapping[t][ident] = k
                trace.append(
                    {
                        "directory": t,
                        "local_id": ident,
                        "kyc": k,
                        "reason": reason,
                        "signals": json.loads(ranked)[0]["signals"],
                    }
                )
            for t, ident, reason in index.execute(
                """SELECT c.directory,c.local_id,d.reason FROM concerns c
                  JOIN decisions d USING(directory,local_id) WHERE c.kyc=? ORDER BY c.directory,c.local_id""",
                (k,),
            ):
                concerns.append(
                    {
                        "directory": t,
                        "local_id": ident,
                        "candidate": k,
                        "reason": reason,
                    }
                )
    return mapping, trace, concerns


def assemble(db, root, *, scope=None, identities=None):
    if scope is None:
        parties, edges, members, expired = ownership(db, root)
        links, trace, issues = decisions(db, members)
    else:
        parties, edges, members, expired = scope
        links, trace, issues = identities
    advisories = []
    if (
        issues
        and json.loads((db.folder / "manifest.json").read_text()).get("profile")
        == "phase11-v1"
    ):
        from .review11 import separate_reviews

        issues, advisories = separate_reviews(db, issues)
    fx = {r["ccy"]: r["usd_per_10000"] for r in db.read("fx") if r["rate_date"] == DAY}

    def usd(amount, ccy):
        if fx.get(ccy, 0) <= 0:
            raise ValueError(f"Missing FX rate for {ccy}")
        return (amount * fx[ccy] + 500000) // 1000000

    data = {
        "kyc": {
            "entities": [
                {
                    "kyc_id": k,
                    "registry": k,
                    "legal_name": r["legal_name"],
                    "is_group": r["is_parent"],
                }
                for k, r in parties.items()
            ],
            "relationships": [
                {
                    "relationship_id": r["_id"],
                    "parent": r["holder"],
                    "child": r["investee"],
                    "kind": r["right"],
                }
                for r in edges
            ],
        },
        "core": {"balances": []},
        "lending": {"facilities": [], "guarantees": [], "collateral": []},
        "trading": {"positions": []},
        "risk": {"limits": []},
    }
    loans = data["lending"]
    # Check the two independent party matches on every servicing reference.
    lines = list(db.read("lines", "borrower_id", links["borrowers"]))
    accounts = defaultdict(list)
    for row in db.read("accounts", "loan_ref", [r["servicing_ref"] for r in lines]):
        accounts[row["loan_ref"]].append(row)
    valid_refs = {r["servicing_ref"] for r in lines}
    for row in db.read("accounts", "cif", links["customers"]):
        if row["loan_ref"] not in valid_refs:
            issues.append(
                {"reason": "missing_resolved_borrower", "account": row["account"]}
            )
    for r in lines:
        k = links["borrowers"][r["borrower_id"]]
        legs = sorted(accounts[r["servicing_ref"]], key=lambda a: a["account"])
        if not legs or any(
            links["customers"].get(a["cif"]) != k or a["ccy"] != r["currency"]
            for a in legs
        ):
            issues.append(
                {
                    "reason": "servicing_identity_or_currency_conflict",
                    "line": r["line_id"],
                }
            )
            continue
        if sum(a["closing_minor"] for a in legs) > r["committed_minor"]:
            raise ValueError("Overdrawn facility")
        loans["facilities"].append(
            {
                "facility_ref": r["line_id"],
                "borrower_code": r["borrower_id"],
                "registration_ref": k,
                "commitment_usd": usd(r["committed_minor"], r["currency"]),
                "collateral_ref": r["pledge_id"],
            }
        )
        # Allocate rounding by cumulative balance so one loan is rounded once.
        cumulative = 0
        for a in legs:
            before = usd(cumulative, a["ccy"])
            cumulative += a["closing_minor"]
            data["core"]["balances"].append(
                {
                    "account_id": a["account"],
                    "customer_code": a["cif"],
                    "facility_ref": r["line_id"],
                    "balance_usd": usd(cumulative, a["ccy"]) - before,
                }
            )
    for r in db.read(
        "pledges", "pledge_id", [f["collateral_ref"] for f in loans["facilities"]]
    ):
        loans["collateral"].append(
            {
                "collateral_ref": r["pledge_id"],
                "value_usd": usd(r["appraised_minor"], r["ccy"]),
            }
        )
    for r in db.read("sureties", "obligor", links["borrowers"]):
        if r["expires"] >= DAY:
            loans["guarantees"].append(
                {
                    "guarantee_id": r["guarantee_id"],
                    "obligor_ref": links["borrowers"][r["obligor"]],
                    "guarantee_usd": usd(r["face_minor"], r["currency"]),
                }
            )
    marks = {}
    for r in db.read("marks", "cp_id", links["counterparties"]):
        tid = r["trade_id"]
        if r["mark_date"] > DAY:
            continue
        if tid in marks and marks[tid]["mark_date"] == r["mark_date"]:
            raise ValueError("Duplicate valuation")
        if tid not in marks or r["mark_date"] > marks[tid]["mark_date"]:
            marks[tid] = r
    for r in marks.values():
        if r["mark_date"] != DAY:
            issues.append({"reason": "stale_valuation", "trade": r["trade_id"]})
            continue
        data["trading"]["positions"].append(
            {
                "position_id": r["trade_id"],
                "counterparty_code": r["cp_id"],
                "registration_number": links["counterparties"][r["cp_id"]],
                "exposure_usd": usd(r["exposure_minor"], r["ccy"]),
            }
        )
    for r in db.read("ceilings", "subject_id", links["subjects"]):
        if active(r):
            data["risk"]["limits"].append(
                {
                    "limit_id": r["policy_id"],
                    "risk_party_code": r["subject_id"],
                    "party_registration": links["subjects"][r["subject_id"]],
                    "limit_usd": r["cap_usd"],
                }
            )
    if parties[root]["is_parent"] and not data["risk"]["limits"]:
        issues.append({"reason": "missing_current_limit"})
    reviews = {}
    for r in db.read("ratings", "subject_id", links["subjects"]):
        k = links["subjects"][r["subject_id"]]
        if r["effective"] <= DAY and (
            k not in reviews or reviews[k]["effective"] < r["effective"]
        ):
            reviews[k] = {
                **r,
                "stale": (AS_OF - date.fromisoformat(r["effective"])).days > 365,
            }
    for k in sorted(members - reviews.keys()):
        issues.append({"reason": "missing_rating", "kyc": k})
    bank = SemanticBank(
        data, inferred_scope=(root, members) if scope is not None else None
    )
    for item in trace:
        bank.source(
            bank.entity(item["kyc"]),
            {
                "customers": "core",
                "borrowers": "lending",
                "subjects": "risk",
                "counterparties": "trading",
            }[item["directory"]],
            item["local_id"],
        )
    for k, review in reviews.items():
        bank.source(bank.entity(k), "risk", review["review_id"])
    extra = {
        "snapshot": db.name,
        "as_of": DAY,
        "member_ids": sorted(members),
        "ratings": reviews,
        "excluded_relationships": [r for r in edges if r["right"] == "minority"]
        + expired,
        "identity_links": trace,
        "exceptions": issues,
        "fx_usd_per_10000": fx,
        "scope_note": "Matched records only. Unmatched identities without candidates cannot be attributed to a group.",
    }
    if advisories:
        extra["pending_identity_reviews"] = advisories
        extra["scope_note"] += (
            f" {len(advisories)} open identity concern(s) have no current product, limit or rating reference."
        )
    return bank, extra


def _agent_detail(bank, extra, result, root_key):
    """Project the same resolved graph into a compact model-visible report."""
    g = bank.graph
    rows = []
    root = bank.entity(root_key)
    direct = set(g.objects(root, E.controlsDirectly))
    for key in sorted(extra["member_ids"]):
        entity = bank.entity(key)
        parts = dict.fromkeys(("drawn", "undrawn", "derivatives", "guarantees"), 0)
        for instrument in g.objects(entity, E.hasInstrument):
            if (instrument, RDF.type, E.CreditFacility) in g:
                drawn = int(g.value(instrument, E.drawnUSD))
                parts["drawn"] += drawn
                parts["undrawn"] += int(g.value(instrument, E.commitmentUSD)) - drawn
            else:
                component = (
                    "derivatives"
                    if (instrument, RDF.type, E.DerivativePosition) in g
                    else "guarantees"
                )
                parts[component] += int(g.value(instrument, E.amountUSD))
        rows.append(
            {
                "name": bank.names[entity],
                "kyc_id": key,
                "control": (
                    "parent"
                    if entity == root
                    else "direct"
                    if entity in direct
                    else "indirect"
                ),
                "components_usd": parts,
                "total_usd": sum(parts.values()),
                "rating": extra["ratings"].get(key),
            }
        )
    totals = result.get("exposure_usd") or result["matched_subtotal_usd"]
    if any(
        sum(r["components_usd"][k] for r in rows) != totals[k]
        for k in ("drawn", "undrawn", "derivatives", "guarantees")
    ):
        raise ValueError("Unreconciled entity breakdown")
    return {
        **result,
        "by_company": rows,
        "control_rule": "controlsDirectly implies controls. Transitive controls includes indirectly controlled subsidiaries once.",
        "indirect_usage_usd": sum(
            r["total_usd"] for r in rows if r["control"] == "indirect"
        ),
        "control_sources": [
            {
                "parent": bank.names[bank.entity(edge["parent"])],
                "child": bank.names[bank.entity(edge["child"])],
                "source_id": edge["relationship_id"],
            }
            for edge in bank.data["kyc"]["relationships"]
            if edge["kind"] == "control"
        ],
        "as_of": extra["as_of"],
        "scope_note": extra["scope_note"],
        "excluded_relationships": extra["excluded_relationships"],
        "exception_count": len(extra["exceptions"]),
    }


class _AgentReads:
    """Collect table names and counts from this actual snapshot read."""

    def __init__(self, db):
        self.db = db
        self.name = db.name
        self.folder = db.folder
        self.tables = defaultdict(int)

    def read(self, table, *args):
        self.tables[table] += 1
        yield from self.db.read(table, *args)


def report(db, root, haircut=0, validate=False, graph=None, *, agent=False):
    bank, extra = assemble(db, root)
    if validate:
        bank.validate()
    if graph:
        graph.parent.mkdir(parents=True, exist_ok=True)
        bank.graph.serialize(destination=str(graph), format="turtle")
    result = bank.analyze(str(bank.entity(root)), haircut)
    if extra["exceptions"]:
        result["matched_subtotal_usd"] = result.pop("exposure_usd")
        result["limit_breach_usd"] = None
        result["status"] = "incomplete_review_required"
    else:
        result["status"] = "resolved_scope"
    if agent:
        return _agent_detail(bank, extra, result, root)
    return {**result, **extra}


class EnterpriseBank:
    def __init__(self, snapshot="bank"):
        self.db = Snapshot(snapshot)

    def find(self, query):
        with self.db.open() as db:
            rows = (
                db.kyc[db.prefix + "parties"]
                .find(
                    {
                        "$or": [
                            {f: {"$regex": re.escape(query), "$options": "i"}}
                            for f in ["legal_name", "aliases"]
                        ]
                    }
                )
                .limit(50)
            )
            return [
                {
                    "entity_id": str(node("entity", r["_id"])),
                    "name": r["legal_name"],
                    "country": r["jurisdiction"],
                }
                for r in rows
            ]

    def agent_analysis(self, group_id, collateral_haircut_pct=0):
        return self.analyze(group_id, collateral_haircut_pct, validate=True, agent=True)

    def analyze(
        self,
        group_id,
        collateral_haircut_pct=0,
        validate=False,
        graph=None,
        *,
        agent=False,
    ):
        root = unquote(group_id.rsplit("/", 1)[-1])
        if group_id != str(node("entity", root)):
            raise ValueError("Invalid entity ID")
        with self.db.open() as db:
            if agent:
                reads = _AgentReads(db)
                result = report(
                    reads, root, collateral_haircut_pct, validate=True, agent=True
                )
                result["table_reads"] = [
                    {"system": SOURCE[k], "table": k, "calls": v}
                    for k, v in reads.tables.items()
                ]
                return result
            return report(db, root, collateral_haircut_pct, validate, graph)

    def by_name(self, name, haircut=0, validate=False, graph=None):
        with self.db.open() as db:
            rows = list(db.read("parties", "legal_name", [name]))
            if len(rows) != 1:
                raise ValueError("Provide a unique legal name or query by KYC ID")
            return report(db, rows[0]["_id"], haircut, validate, graph)
