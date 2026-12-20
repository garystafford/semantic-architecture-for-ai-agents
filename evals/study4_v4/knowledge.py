"""Ephemeral direct assertions and independently checked entailments."""

from importlib.metadata import version
from time import monotonic
from urllib.parse import quote, unquote

from owlrl import DeductiveClosure, OWLRL_Semantics
from rdflib import OWL, RDF, RDFS, Graph, Namespace, URIRef

from .contract import DAY, ROOT, Halt, active, digest

E = Namespace("https://example.org/esi/finance#")
BASE = "urn:study4:"
MAP_VERSION = "3.2.1"
MAPPING = {
    "parties": "_id -> LegalEntity, is_parent -> GroupParent",
    "ownership": "active holder -> investee via controlsDirectly if right=control, ownsMinorityInterestIn if minority",
    "lines": "line_id CreditFacility, borrower_id via borrowers hasInstrument, pledge_id securedBy",
    "sureties": "unexpired guarantee_id Guarantee, obligor via borrowers hasInstrument",
    "marks": "current trade_id DerivativePosition, cp_id via counterparties hasInstrument",
    "pledges": "valued pledge_id Collateral",
    "ceilings": "active policy_id RiskLimit, subject_id via subjects hasRiskLimit",
}
TYPES = {
    "lines": ("line_id", "CreditFacility", "borrowers", "borrower_id"),
    "sureties": ("guarantee_id", "Guarantee", "borrowers", "obligor"),
    "marks": ("trade_id", "DerivativePosition", "counterparties", "cp_id"),
    "ceilings": ("policy_id", "RiskLimit", "subjects", "subject_id"),
}


def node(value):
    return URIRef(BASE + quote(str(value), safe=""))


def label(term):
    s = str(term)
    if s.startswith(BASE):
        return unquote(s[len(BASE) :])
    if s.startswith(str(E)):
        return s[len(str(E)) :]
    return s


def load():
    if version("owlrl") != "7.6.2" or version("rdflib") != "7.6.0":
        raise Halt("engine drift")
    g = Graph()
    for name in ["finance", "fibo"]:
        g.parse(ROOT / "esi" / f"{name}.ttl", format="turtle")
    return g


def inspect(g, role):
    return {
        "version": MAP_VERSION,
        "axioms": sorted([[label(i) for i in t] for t in g]),
        "fields": {t: v for t, v in MAPPING.items() if allowed(role, t)},
    }


def allowed(role, t):
    from esi.enterprise.store import SOURCE

    return SOURCE[t] in role.sources


def assertions(records, links, role):
    facts = {}
    for ref, r in records.items():
        t = ref.split(":")[0]
        role.table(t)
        if t == "parties":
            facts[
                node(r["_id"]),
                RDF.type,
                E.GroupParent if r.get("is_parent") else E.LegalEntity,
            ] = [ref]
        elif (
            t == "ownership"
            and {"holder", "investee", "right", "valid_from", "valid_until"} <= r.keys()
            and active(r)
        ):
            p = {
                "control": E.controlsDirectly,
                "minority": E.ownsMinorityInterestIn,
            }.get(r["right"])
            if p:
                facts[node(r["holder"]), p, node(r["investee"])] = [ref]
        elif t == "pledges" and r.get("valued_on", "~") <= DAY:
            facts[node(r["pledge_id"]), RDF.type, E.Collateral] = [ref]
        elif t in TYPES:
            if t == "marks" and r["mark_date"] != DAY:
                continue
            if t == "sureties" and r.get("expires", "") < DAY:
                continue
            if t == "ceilings" and (
                not {"valid_from", "valid_until"} <= r.keys() or not active(r)
            ):
                continue
            field, kind, directory, owner = TYPES[t]
            instrument = node(r[field])
            facts[instrument, RDF.type, E[kind]] = [ref]
            if t == "lines" and r.get("pledge_id"):
                facts[instrument, E.securedBy, node(r["pledge_id"])] = [ref]
            local = r.get(owner)
            k = links.get((directory, local))
            if k and role.identity:
                facts[
                    node(k),
                    E.hasRiskLimit if t == "ceilings" else E.hasInstrument,
                    instrument,
                ] = [ref, f"id:{directory}:{local}"]
    return facts


def validate(g, facts, closure):
    # Reference proofs are used only to check OWL output, never as a replacement engine.
    direct = (E.controlsDirectly, RDFS.subPropertyOf, E.controls)
    trans = (E.controls, RDF.type, OWL.TransitiveProperty)
    # The unchanged ontology entails this even when a page contains minority facts only.
    if (E.LegalEntity, RDFS.subClassOf, E.LegalEntity) not in closure:
        raise Halt("OWL closure missing")
    for s, p, o in facts:
        for prop, term in ((RDFS.domain, s), (RDFS.range, o)):
            if any((term, RDF.type, c) not in closure for c in g.objects(p, prop)):
                raise Halt("missing domain/range inference")
    paths = {
        (s, o): refs
        for (s, p, o), refs in facts.items()
        if p == E.controlsDirectly and direct in g
    }
    if trans in g:
        while True:
            extra = {
                (s, z): left + right
                for (s, m), left in paths.items()
                for (y, z), right in paths.items()
                if m == y and (s, z) not in paths
            }
            if not extra:
                break
            paths.update(extra)
    observed = {
        (s, o)
        for s, o in closure.subject_objects(E.controls)
        if str(s).startswith(BASE)
    }
    if observed != set(paths):
        raise Halt("OWL control proof mismatch")
    out = []
    for s, o in sorted(observed):
        refs = paths[s, o]
        out.append(
            {
                "id": f"controls:{label(s)}:{label(o)}",
                "rows": refs,
                "axioms": ["controlsDirectly subPropertyOf controls"]
                + (["controls TransitiveProperty"] if len(refs) > 1 else []),
            }
        )
    for (s, p, o), refs in facts.items():
        if p != RDF.type:
            continue
        for parent in g.objects(o, RDFS.subClassOf):
            if (s, RDF.type, parent) not in closure:
                raise Halt("missing class entailment")
            out.append(
                {
                    "id": f"type:{label(s)}:{label(parent)}",
                    "rows": refs,
                    "axioms": [f"{label(o)} subClassOf {label(parent)}"],
                }
            )
    return out


class Knowledge:
    def __init__(self, role):
        start = monotonic()
        self.g = load()
        self.load_time = monotonic() - start
        self.role = role
        self.facts = {}
        self.results = []

    def update(self, records, links):
        start = monotonic()
        facts = assertions(records, links, self.role)
        mapped = monotonic()
        if facts == self.facts:
            return None
        graph = Graph()
        graph += self.g
        for fact in facts:
            graph.add(fact)
        DeductiveClosure(OWLRL_Semantics).expand(graph)
        finished = monotonic()
        proofs = validate(self.g, facts, graph)
        self.facts = facts
        self.results = [
            v
            for v in proofs
            if self.role.indirect
            or not v["id"].startswith("controls:")
            or len(v["rows"]) == 1
        ]
        direct = sorted(
            [
                {"triple": [label(i) for i in f], "rows": refs}
                for f, refs in facts.items()
            ],
            key=lambda v: v["triple"],
        )
        return {
            "engine": "owlrl 7.6.2",
            "as_of": DAY,
            "mapped_seconds": mapped - start,
            "reason_seconds": finished - mapped,
            "direct": direct,
            "input_hash": digest(direct),
            "inferences": self.results,
        }
