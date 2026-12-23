"""Check the graph as emitted, before its manifest can be activated."""

from pyshacl import validate
from rdflib import BNode, Graph, Literal, URIRef
from rdflib.namespace import RDF, SH

from hc16 import credit_catalog as catalog
from hc16.contract import require


def validated_links(table, events):
    triples = list(catalog.links(table, events))
    if not events:
        return []
    graph = Graph()
    for a, b, c in triples:
        graph.add((URIRef(a), URIRef(b), URIRef(c)))
    require(
        len(set(graph.subjects())) == len(events), "lost or duplicate record versions"
    )
    shapes = Graph()
    shape = BNode()
    shapes.add((shape, RDF.type, SH.NodeShape))
    for source, _, col, target, p in catalog.bindings():
        if source != table:
            continue
        prop = BNode()
        shapes.add((shape, SH.targetSubjectsOf, URIRef(p)))
        shapes.add((shape, SH.property, prop))
        shapes.add((prop, SH.path, URIRef(p)))
        shapes.add((prop, SH.nodeKind, SH.IRI))
        shapes.add((prop, SH.pattern, Literal("^" + catalog.BASE + target + "/.+")))
        shapes.add((prop, SH.minCount, Literal(int(col != "parent_limit"))))
        shapes.add((prop, SH.maxCount, Literal(1)))
    ok, _, report = validate(graph, shacl_graph=shapes, abort_on_first=True)
    require(ok, "credit graph violates " + table + " shapes " + report[:300])
    return triples
