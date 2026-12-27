"""Check the graph as emitted, before its manifest can be activated."""

from pyshacl import validate
from rdflib import BNode, Graph, Literal, URIRef
from rdflib.namespace import RDF, SH

from harbor import credit_catalog as catalog
from harbor.contract import require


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
        shapes.add(
            (
                prop,
                SH.minCount,
                Literal(int(f"{table}.{col}" not in catalog.BINDINGS["optional"])),
            )
        )
        shapes.add((prop, SH.maxCount, Literal(1)))
    ok, _, report = validate(graph, shacl_graph=shapes, abort_on_first=True)
    require(ok, "credit graph violates " + table + " shapes " + report[:300])
    return triples


def validate_definitions(graph):
    """Only definition nodes may enter the public ontology graph."""
    from pathlib import Path

    from rdflib.namespace import OWL

    shapes = Graph().parse(
        Path(__file__).with_name("credit-measures.ttl"), format="turtle"
    )
    ok, _, report = validate(graph, shacl_graph=shapes, abort_on_first=True)
    require(ok, "invalid business definitions " + report[:300])
    base = catalog.BASE
    measures = {URIRef(base + "measure." + key) for key in catalog.RULES["measures"]}
    require(
        set(graph.subjects(RDF.type, URIRef(base + "BusinessMeasure"))) == measures,
        "measure completeness",
    )
    require(
        not any(
            str(p).endswith("securedBy")
            for p in graph.subjects(RDF.type, OWL.ObjectProperty)
        ),
        "ambiguous security interest",
    )
    rule_type = URIRef(base + "BusinessRule")
    applies = URIRef(base + "appliesRule")
    require(
        set(graph.subjects(RDF.type, rule_type))
        == {URIRef(base + "rule." + s) for s in catalog.RULES["rules"]},
        "incomplete business rules",
    )
    for name, measure in catalog.RULES["measures"].items():
        expected = {URIRef(base + "rule." + s) for s in measure["applies"].split()}
        require(
            set(graph.objects(URIRef(base + "measure." + name), applies)) == expected,
            "incomplete measure scope",
        )
    for s, p, o in graph:
        for node in (s, p, o):
            if isinstance(node, URIRef) and str(node).startswith(base):
                require(
                    "/" not in str(node)[len(base) :], "private instance in definitions"
                )
