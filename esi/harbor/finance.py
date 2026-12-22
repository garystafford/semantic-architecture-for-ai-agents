"""Reconcile native observations to the close and reuse the existing exposure rules."""

from collections import Counter, defaultdict
from contextlib import closing
from datetime import date

from rdflib import RDF, Literal

from ..enterprise.report import _agent_detail, active, assemble, decisions
from ..enterprise.store import DATES, SOURCE
from ..semantic import E, node
from .contracts import AMOUNTS, JOINS, KEYS
from .inventory import keys, projected
from .release import REFERENCE, inventory
from .source import DAY, HERE, Bank, digest


def validate_rows(table, rows):
    for row in rows:
        for field in row.keys() & DATES:
            if date.fromisoformat(row[field]).isoformat() != row[field]:
                raise ValueError("Invalid date")
        for field, scheme in [
            ("currency", "currency"),
            ("ccy", "currency"),
            ("product", "product"),
            ("form", "product"),
            ("grade", "grade"),
        ]:
            if field in row and row[field] not in REFERENCE[scheme]:
                raise ValueError("Unmapped code")
        if table in AMOUNTS:
            value = row[AMOUNTS[table]]
            if type(value) != int or value < 0:
                raise ValueError("Invalid amount")
        if table == "ceilings" and (
            row["valid_until"] < row["valid_from"] or row["cap_usd"] <= 0
        ):
            raise ValueError("Invalid limit")
        if (
            row.get("opened", "") > DAY
            or row.get("valued_on", "") > DAY
            or row.get("maturity", DAY) < DAY
        ):
            raise ValueError("Outside snapshot")
    if table == "fx":
        applicable = [r for r in rows if r["rate_date"] == DAY]
        if len({r["ccy"] for r in applicable}) != len(applicable) or any(
            type(r["usd_per_10000"]) != int or r["usd_per_10000"] <= 0
            for r in applicable
        ):
            raise ValueError("Ambiguous or invalid FX")
    if table == "marks":
        trades = {}
        for r in rows:
            key = r["trade_id"]
            if trades.setdefault(key, r["cp_id"]) != r["cp_id"]:
                raise ValueError("Ambiguous counterparty")
    if table == "lines" and len({r["servicing_ref"] for r in rows}) != len(rows):
        raise ValueError("Ambiguous servicing join")


class Reads:
    def __init__(self, db, inv, audit):
        self.db, self.inv, self.audit = db, inv, audit
        self.name, self.folder = db.name, db.folder
        self.rows = defaultdict(dict)
        self.operations = audit["native"] = []

    def check(self, table, field, values, rows):
        expected = {}
        if field:
            column = "bridge" if field == "loan_ref" else "owner"
            for v in set(values):
                expected.update(
                    self.inv.execute(
                        f"SELECT k,h FROM records WHERE t=? AND {column}=?", (table, v)
                    )
                )
        else:
            expected.update(
                self.inv.execute("SELECT k,h FROM records WHERE t=?", (table,))
            )
        actual = {keys(table, r): digest(projected(table, r)) for r in rows}
        if len(actual) != len(rows) or actual != expected:
            raise ValueError("Source reconciliation failed: " + table)

    def verify_inputs(self, selections):
        """Verify only the release inputs in scope. Never use checks to expand membership."""
        for table, field, values in selections:
            if field and not values:
                continue
            rows = [projected(table, r) for r in self.db.read(table, field, values)]
            self.check(table, field, values, rows)
            # Directory attributes stay private, including in the reviewer view.
            self.audit.setdefault("version_checks", []).append(
                {
                    "system": SOURCE[table],
                    "table": table,
                    "field": field,
                    "keys": sorted(values or []),
                    "count": len(rows),
                    "digest": digest(sorted(digest(row) for row in rows)),
                }
            )

    def read(self, table, field=None, values=None):
        if field and not values:
            return []
        if field != JOINS[table] and (table, field) != ("accounts", "loan_ref"):
            raise ValueError("Unsupported join")
        rows = [projected(table, r) for r in self.db.read(table, field, values)]
        self.operations.append(
            {
                "system": SOURCE[table],
                "table": table,
                "field": field,
                "keys": sorted(values or []),
                "rows": rows,
            }
        )
        self.check(table, field, values, rows)
        validate_rows(table, rows)
        self.rows[table].update({keys(table, r): r for r in rows})
        return rows


def evidence(reader, bank, extra):
    g = bank.graph
    fx = extra["fx_usd_per_10000"]
    observations = []
    facilities = {
        r["servicing_ref"]: r["line_id"] for r in reader.rows["lines"].values()
    }
    legs = {r["account_id"]: r for r in bank.data["core"]["balances"]}
    for t, amount in AMOUNTS.items():
        for r in reader.rows[t].values():
            key = keys(t, r)
            if (
                t == "marks"
                and r["mark_date"] != DAY
                or t == "sureties"
                and r["expires"] < DAY
            ):
                observations.append({"table": t, "key": key, "excluded": "off_close"})
                continue
            ccy = r.get("currency", r.get("ccy"))
            rate = fx[ccy]
            usd = (r[amount] * rate + 500000) // 1000000
            obs = node("observation", t + "/" + key)
            g.add((obs, RDF.type, E.Observation))
            for prop, value in [
                (E.sourceId, key),
                (E.currency, ccy),
                (E.fxRate, rate),
                (E.minorUnits, r[amount]),
            ]:
                g.add((obs, prop, Literal(value)))
            if t == "accounts":
                f = facilities[r["loan_ref"]]
                if legs[key]["facility_ref"] != f:
                    raise ValueError("Conflicting facility")
                usd = legs[key]["balance_usd"]
                g.add((obs, RDF.type, E.AccountLeg))
                g.add((obs, E.facility, node("facility", f)))
            observations.append(
                {
                    "table": t,
                    "key": key,
                    "minor": r[amount],
                    "currency": ccy,
                    "rate": rate,
                    "rate_date": DAY,
                    "usd": usd,
                }
            )
    contributions = []
    for record in bank.data["lending"]["facilities"]:
        key = record["facility_ref"]
        drawn = bank.balances[key]
        contributions.append(
            {
                "key": key,
                "kyc": record["registration_ref"],
                "drawn": drawn,
                "undrawn": record["commitment_usd"] - drawn,
            }
        )
    for record in bank.data["trading"]["positions"]:
        contributions.append(
            {
                "key": record["position_id"],
                "kyc": record["registration_number"],
                "derivatives": record["exposure_usd"],
            }
        )
    for record in bank.data["lending"]["guarantees"]:
        contributions.append(
            {
                "key": record["guarantee_id"],
                "kyc": record["obligor_ref"],
                "guarantees": record["guarantee_usd"],
            }
        )
    reader.audit.update(
        contributions=contributions,
        observations=observations,
        rounding="(minor * usd_per_10000 + 500000) // 1000000. Allocate account legs by differences of rounded cumulative balances in account order.",
        mapped={k: v for k, v in bank.data.items() if k != "kyc"},
        selected_ratings=extra["ratings"],
        active_policies=[r for r in reader.rows["ceilings"].values() if active(r)],
        exceptions=extra["exceptions"],
        excluded_edges=extra["excluded_relationships"],
    )


def summarize(bank, extra, root, haircut):
    bank.validate(shapes_path=HERE / "financial.ttl")
    result = bank.analyze(str(bank.entity(root)), haircut)
    blocking = {r["reason"] for r in extra["exceptions"]} - {
        "missing_current_limit",
        "missing_rating",
    }
    if blocking:
        result["matched_subtotal_usd"] = result.pop("exposure_usd")
        result["limit_breach_usd"] = None
        result["status"] = "incomplete_review_required"
    elif result["risk_limit_usd"] is None:
        result["status"] = "missing_current_limit"
    else:
        result["status"] = "resolved_scope"
    extra["scope_note"] = (
        "Fixed bank close. "
        + {
            "resolved_scope": "Reconciled to source inventory and recorded identity candidates.",
            "incomplete_review_required": "Matched subtotal only. Review required. No limit decision.",
            "missing_current_limit": "Usage reconciled. No current limit, breach or projection available.",
        }[result["status"]]
    )
    answer = _agent_detail(bank, extra, result, root)
    # Keep local directory keys, external parties and identity reviews out of analyst output.
    answer["excluded_relationships"] = [
        {
            "source_id": e["_id"],
            "right": e["right"],
            "valid_from": e["valid_from"],
            "valid_until": e["valid_until"],
        }
        for e in extra["excluded_relationships"]
    ]
    for row in answer["by_company"]:
        if row["rating"]:
            row["rating"] = {
                k: v for k, v in row["rating"].items() if k != "subject_id"
            }
    return answer


class Engine:
    def __init__(self, graph, folder, index, unbounded):
        self.graph, self.folder, self.index, self.unbounded = (
            graph,
            folder,
            index,
            unbounded,
        )

    def lookup(self, roots, query, audit):
        with Bank(self.folder).open() as db, closing(inventory(self.index)) as inv:
            rows = Reads(db, inv, audit).read("parties", "_id", roots)
            return [
                r
                for r in rows
                if r["is_parent"]
                and any(
                    query.casefold() in name.casefold()
                    for name in [r["legal_name"], *r["aliases"]]
                )
            ]

    def recheck(self, selections, audit):
        self.graph.ready()
        with Bank(self.folder).open() as db, closing(inventory(self.index)) as inv:
            Reads(db, inv, audit).verify_inputs(selections)

    def analyze(self, root, haircut, audit):
        with Bank(self.folder).open() as db, closing(inventory(self.index)) as inv:
            reader = Reads(db, inv, audit)
            reader.read("parties", "_id", [root])
            scope = self.graph.scope(root, reader, audit)
            members = scope[2]
            identities = decisions(reader, members)
            mapping, links, issues = identities
            self.graph.verify(members, links, audit)
            # Jena has already decided scope. These independent, nonrecursive
            # comparisons can only invalidate it, never add a member or a path.
            reader.verify_inputs(
                [
                    ("parties", "_id", members),
                    ("ownership", "holder", members),
                    *((table, KEYS[table][0], ids) for table, ids in mapping.items()),
                ]
            )
            audit["identities"] = [
                {k: v for k, v in r.items() if k != "signals"} for r in links
            ]
            if self.unbounded:
                issues.append({"reason": "unbounded_source_references"})
            bank, extra = assemble(reader, root, scope=scope, identities=identities)
            if any(
                r["reason"]
                in (
                    "servicing_identity_or_currency_conflict",
                    "missing_resolved_borrower",
                )
                for r in issues
            ):
                raise ValueError("Unreconciled facility")
            for k, r in extra["ratings"].items():
                if (
                    sum(
                        mapping["subjects"][v["subject_id"]] == k
                        and v["effective"] == r["effective"]
                        for v in reader.rows["ratings"].values()
                    )
                    != 1
                ):
                    raise ValueError("Tied rating")
            evidence(reader, bank, extra)
            answer = summarize(bank, extra, root, haircut)
            for company in answer["by_company"]:
                for component, amount in company["components_usd"].items():
                    if amount != sum(
                        r.get(component, 0)
                        for r in audit["contributions"]
                        if r["kyc"] == company["kyc_id"]
                    ):
                        raise ValueError("Unreconciled instrument contribution")
            answer["table_reads"] = [
                {"table": t, "system": SOURCE[t], "calls": n}
                for t, n in Counter(r["table"] for r in reader.operations).items()
            ]
            return answer
