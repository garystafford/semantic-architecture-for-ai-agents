"""Explicit RDF subproperty and control closure, with assertion lineage."""

from pathlib import Path
from rdflib import Graph, Namespace, RDF, RDFS, OWL, Literal
from service import DAY

E = Namespace("https://example.org/esi/finance#")
I = Namespace("urn:harbor:entity:")
A = Namespace("urn:harbor:evidence:")


class Domain:
    def define(self):
        self.predicates = {
            "control": E.controlsDirectly,
            "minority": E.ownsMinorityInterestIn,
        }

    def classify(self, r):
        if r["start"] > DAY or (r["end"] and r["end"] < DAY):
            return "inactive"
        prop = self.predicates.get(r["kind"], E.otherLink)
        if E.controls in self.g.transitive_objects(prop, RDFS.subPropertyOf):
            return "control"
        return "other"

    def __init__(self, rows, policy, cut):
        self.policy = policy
        self.rows = [r for r in rows if r["seen"] <= cut]
        self.g = g = Graph().parse(
            Path(__file__).with_name("finance.ttl"), format="turtle"
        )
        self.define()
        self.classified = []
        for r in self.rows:
            a, b = I[r["parent"]], I[r["child"]]
            ref = A[r["ref"]]
            prop = self.predicates.get(r["kind"], E.otherLink)
            state = self.classify(r)
            self.classified.append((r, state))
            for k, v in [
                (RDF.type, RDF.Statement),
                (RDF.subject, a),
                (RDF.predicate, prop),
                (RDF.object, b),
                (E.decision, Literal(state)),
                (E.sourceId, Literal(r["ref"])),
            ]:
                g.add((ref, k, v))
            if state in ("control", "review"):
                g.add((a, prop, b))
                if state == "control":
                    g.add((a, E.controls, b))
        if (E.controls, RDF.type, OWL.TransitiveProperty) not in g:
            raise ValueError("Ontology drift")
        for a in set(g.subjects(E.controls, None)):
            for b in list(g.transitive_objects(a, E.controls)):
                if a != b:
                    g.add((a, E.controls, b))

    def resolve(self, root):
        members = {root} | {
            str(b)[len(I) :] for b in self.g.objects(I[root], E.controls)
        }
        return members, set()

    def weight(self):
        return (1, 1)
