"""A materialized RDF graph and deterministic, traceable exposure calculation."""

from collections import defaultdict
from pathlib import Path
from urllib.parse import quote

from rdflib import RDF, RDFS, Graph, Literal, Namespace, URIRef

from .data import PRIMARY_KEYS

E = Namespace("https://example.org/esi/finance#")
I = Namespace("https://example.org/esi/instance/")


def node(kind, key):
    return I[f"{kind}/{quote(str(key), safe='')}"]


class SemanticBank:
    def __init__(self, data, *, inferred_scope=None):
        self.inferred_scope = inferred_scope
        self.data = data
        self.graph = Graph().parse(
            Path(__file__).with_name("finance.ttl"), format="turtle"
        )
        self.graph.parse(Path(__file__).with_name("fibo.ttl"), format="turtle")
        self.graph.bind("esi", E)
        self.names = {}
        self.registry = {}
        self.build()

    def validate(self, *, shapes_path=None):
        from pyshacl import validate

        shapes = Graph().parse(
            shapes_path or Path(__file__).with_name("shapes.ttl"), format="turtle"
        )
        conforms, _, details = validate(self.graph, shacl_graph=shapes)
        if not conforms:
            raise ValueError(f"SHACL validation failed: {details}")

    def source(self, subject, system, key):
        s = node("source", f"{system}/{key}")
        self.graph.add((s, RDF.type, E.SourceRecord))
        self.graph.add((s, E.sourceSystem, Literal(system)))
        self.graph.add((s, E.sourceId, Literal(key)))
        self.graph.add((subject, E.hasSourceRecord, s))

    def entity(self, key):
        if key not in self.registry:
            raise ValueError(f"Unresolved registration: {key}")
        return self.registry[key]

    def build(self):
        g, d = self.graph, self.data
        for system, tables in d.items():
            for table, rows in tables.items():
                keys = set()
                for row in rows:
                    key = row[PRIMARY_KEYS[table]]
                    if key in keys:
                        raise ValueError(f"Duplicate {system}.{table} {key}")
                    keys.add(key)
                    for field, amount in row.items():
                        if field.endswith("_usd") and (
                            type(amount) is not int or amount < 0
                        ):
                            raise ValueError(f"Invalid {field} for {key}")
        for row in d["kyc"]["entities"]:
            reg = row["registry"]
            if reg in self.registry:
                raise ValueError(f"Ambiguous registry: {reg}")
            e = node("entity", reg)
            self.registry[reg] = e
            self.names[e] = row["legal_name"]
            g.add((e, RDF.type, E.GroupParent if row["is_group"] else E.LegalEntity))
            g.add((e, RDFS.label, Literal(row["legal_name"])))
            self.source(e, "kyc", row["kyc_id"])
        for row in d["kyc"]["relationships"]:
            a, b = self.entity(row["parent"]), self.entity(row["child"])
            if row["kind"] not in ("control", "minority"):
                raise ValueError(f"Unknown relationship: {row['kind']}")
            predicate = (
                E.controlsDirectly
                if row["kind"] == "control"
                else E.ownsMinorityInterestIn
            )
            g.add((a, predicate, b))
            # Reified source assertion for relationship lineage.
            assertion = node("relationship", row["relationship_id"])
            g.add((assertion, RDF.type, RDF.Statement))
            g.add((assertion, RDF.subject, a))
            g.add((assertion, RDF.predicate, predicate))
            g.add((assertion, RDF.object, b))
            self.source(assertion, "kyc", row["relationship_id"])
        for r in d["lending"]["collateral"]:
            c = node("collateral", r["collateral_ref"])
            g.add((c, RDF.type, E.Collateral))
            g.add((c, E.amountUSD, Literal(r["value_usd"])))
            self.source(c, "lending", r["collateral_ref"])
        for r in d["lending"]["facilities"]:
            e, f = (
                self.entity(r["registration_ref"]),
                node("facility", r["facility_ref"]),
            )
            g.add((e, E.hasInstrument, f))
            g.add((f, RDF.type, E.CreditFacility))
            g.add((f, E.commitmentUSD, Literal(r["commitment_usd"])))
            g.add((f, E.securedBy, node("collateral", r["collateral_ref"])))
            self.source(e, "lending", r["borrower_code"])
            self.source(f, "lending", r["facility_ref"])
        facilities = {r["facility_ref"]: r for r in d["lending"]["facilities"]}
        self.balances = defaultdict(int)
        for r in d["core"]["balances"]:
            if r["facility_ref"] not in facilities:
                raise ValueError(f"Unknown facility: {r['facility_ref']}")
            f = facilities[r["facility_ref"]]
            self.balances[r["facility_ref"]] += r["balance_usd"]
            self.source(self.entity(f["registration_ref"]), "core", r["customer_code"])
            self.source(node("facility", r["facility_ref"]), "core", r["account_id"])
        for key, amount in self.balances.items():
            g.add((node("facility", key), E.drawnUSD, Literal(amount)))
        for system, table, id_key, reg_key, typ in [
            ("lending", "guarantees", "guarantee_id", "obligor_ref", E.Guarantee),
            (
                "trading",
                "positions",
                "position_id",
                "registration_number",
                E.DerivativePosition,
            ),
        ]:
            for r in d[system][table]:
                e, inst = self.entity(r[reg_key]), node(table, r[id_key])
                g.add((e, E.hasInstrument, inst))
                g.add((inst, RDF.type, typ))
                self.source(inst, system, r[id_key])
                amount = (
                    r["exposure_usd"] if system == "trading" else r["guarantee_usd"]
                )
                g.add((inst, E.amountUSD, Literal(amount)))
                if system == "trading":
                    self.source(e, system, r["counterparty_code"])
        for r in d["risk"]["limits"]:
            e, lim = self.entity(r["party_registration"]), node("limit", r["limit_id"])
            g.add((e, E.hasRiskLimit, lim))
            g.add((lim, RDF.type, E.RiskLimit))
            g.add((lim, E.amountUSD, Literal(r["limit_usd"])))
            self.source(e, "risk", r["risk_party_code"])
            self.source(lim, "risk", r["limit_id"])
        if self.inferred_scope is not None:
            # The service only materializes answers already returned by Jena.
            root, members = self.inferred_scope
            for member in members - {root}:
                g.add((self.entity(root), E.controls, self.entity(member)))
        else:
            # Explicit limited entailment: the declared subproperty and transitive property.
            for a, b in list(g.subject_objects(E.controlsDirectly)):
                g.add((a, E.controls, b))
            for a in set(g.subjects(E.controlsDirectly, None)):
                for b in list(g.transitive_objects(a, E.controlsDirectly)):
                    if b != a:
                        g.add((a, E.controls, b))
        for subject, typ in list(g.subject_objects(RDF.type)):
            for parent in g.transitive_objects(typ, RDFS.subClassOf):
                g.add((subject, RDF.type, parent))

    def find(self, query):
        matches = [
            {"entity_id": str(e), "name": name}
            for e, name in self.names.items()
            if query.casefold() in name.casefold()
        ]
        matches.sort(
            key=lambda r: (r["name"].casefold() != query.casefold(), r["name"])
        )
        return matches[:50]

    def analyze(self, group_id, collateral_haircut_pct=0):
        if (
            type(collateral_haircut_pct) is not int
            or not 0 <= collateral_haircut_pct <= 100
        ):
            raise ValueError("haircut must be integer 0..100")
        root = URIRef(group_id)
        if root not in self.names:
            raise ValueError("Unknown entity ID; search first")
        g, d = self.graph, self.data
        members = {root} | set(g.objects(root, E.controls))
        regs = {k for k, v in self.registry.items() if v in members}
        facilities = [
            r for r in d["lending"]["facilities"] if r["registration_ref"] in regs
        ]
        balances = self.balances
        drawn = undrawn = 0
        collateral = defaultdict(list)
        evidence = []
        for f in facilities:
            key = f["facility_ref"]
            if key not in balances:
                raise ValueError(f"Missing core balance: {key}")
            val = balances[key]
            if not 0 <= val <= f["commitment_usd"]:
                raise ValueError(f"Invalid drawn amount: {key}")
            drawn += val
            undrawn += f["commitment_usd"] - val
            collateral[f["collateral_ref"]].append(key)
            evidence.append({"source": "lending", "id": key})
        keys = {f["facility_ref"] for f in facilities}
        evidence += [
            {"source": "core", "id": b["account_id"]}
            for b in d["core"]["balances"]
            if b["facility_ref"] in keys
        ]
        trades = [
            r for r in d["trading"]["positions"] if r["registration_number"] in regs
        ]
        guarantees = [r for r in d["lending"]["guarantees"] if r["obligor_ref"] in regs]
        derivative = sum(r["exposure_usd"] for r in trades)
        guarantee = sum(r["guarantee_usd"] for r in guarantees)
        evidence += [{"source": "trading", "id": r["position_id"]} for r in trades]
        evidence += [{"source": "lending", "id": r["guarantee_id"]} for r in guarantees]
        evidence += [
            {"source": "kyc", "id": r["kyc_id"]}
            for r in d["kyc"]["entities"]
            if r["registry"] in regs
        ]
        evidence += [
            {"source": "kyc", "id": r["relationship_id"]}
            for r in d["kyc"]["relationships"]
            if r["parent"] in regs and r["child"] in regs and r["kind"] == "control"
        ]
        limits = list(g.objects(root, E.hasRiskLimit))
        if len(limits) > 1:
            raise ValueError("Multiple risk limits; policy resolution required")
        limit = int(g.value(limits[0], E.amountUSD)) if limits else None
        evidence += [
            {"source": "risk", "id": str(g.value(s, E.sourceId))}
            for l in limits
            for s in g.objects(l, E.hasSourceRecord)
        ]
        total = drawn + undrawn + derivative + guarantee
        coll_rows = {r["collateral_ref"]: r for r in d["lending"]["collateral"]}
        if missing := set(collateral).difference(coll_rows):
            raise ValueError(f"Missing collateral: {sorted(missing)}")
        unique_collateral = sum(coll_rows[k]["value_usd"] for k in collateral)
        evidence += [{"source": "lending", "id": k} for k in sorted(collateral)]
        return {
            "group": self.names[root],
            "entities": sorted(self.names[e] for e in members),
            "direct_control_edges": sorted(
                [
                    {"parent": self.names[a], "child": self.names[b]}
                    for a, b in g.subject_objects(E.controlsDirectly)
                    if a in members and b in members
                ],
                key=lambda x: (x["parent"], x["child"]),
            ),
            "exposure_usd": {
                "drawn": drawn,
                "undrawn": undrawn,
                "derivatives": derivative,
                "guarantees": guarantee,
                "gross_commitment_exposure": total,
            },
            "risk_limit_usd": limit,
            "limit_breach_usd": max(0, total - limit) if limit is not None else None,
            "shared_collateral_within_group": {
                k: sorted(v) for k, v in sorted(collateral.items()) if len(v) > 1
            },
            "unique_collateral_usd": unique_collateral,
            "haircut_pct": collateral_haircut_pct,
            "stressed_collateral_usd": unique_collateral
            * (100 - collateral_haircut_pct)
            // 100,
            "metric_note": "Synthetic gross commitment exposure; not regulatory EAD or net loss. Guarantees are separate obligations; no credit conversion, netting or collateral deduction. Collateral value shown separately; legal enforceability not modeled.",
            "evidence": sorted(evidence, key=lambda row: (row["source"], row["id"])),
        }
