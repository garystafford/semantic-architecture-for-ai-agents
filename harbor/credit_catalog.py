"""Harbor 2.0 source contract and versioned path bindings. No customer facts."""

import os

from .contract import canonical, digest, require
from .edition import BINDINGS, KNOWLEDGE, REFERENCE, validate_policy
from .edition import POLICY as RULES

SCHEMA = BINDINGS["schema"]
TIME = BINDINGS["time"]
FIELDS = {t: fields.split() + TIME for t, (_, fields) in SCHEMA.items()}
SOURCE = {t: s for t, (s, _) in SCHEMA.items()}
NUMBERS = set(BINDINGS["numbers"])
PATHS = BINDINGS["paths"]
VIEWS = BINDINGS["views"]
POLICY = KNOWLEDGE["terms.ttl"]
INVENTORY = BINDINGS["inventory"]
VERSION = digest(KNOWLEDGE)
BASE = "urn:harbor:credit:"
COVER_VERSION = "global-credit-v1"


def expanded(name):
    return name in os.getenv("HARBOR_PORTFOLIOS", "").split(",") or name.startswith(
        "h16v5"
    )


def bindings():
    """One predicate per role and domain. Keys are source-owned and never public."""
    for source, (kind, columns) in PATHS.items():
        for spec in columns.split():
            column, target = spec.split(":")
            yield source, kind, column, target, BASE + kind + "." + column


def links(table, rows):
    from urllib.parse import quote

    key = FIELDS[table][0]
    paths = [(kind, c, target, p) for t, kind, c, target, p in bindings() if t == table]
    for row in rows:
        for kind, col, target, predicate in paths:
            require(
                row[col] or f"{table}.{col}" in BINDINGS["optional"],
                "missing relationship endpoint",
            )
            if not row[col]:
                continue
            # Time belongs to the assignment. Revisions remain independently readable.
            version = "/".join(quote(row[f], safe="") for f in [key, *TIME])
            yield (
                BASE + kind + "/" + version,
                predicate,
                BASE + target + "/" + quote(row[col], safe=""),
            )


def definitions(g):
    from rdflib import Literal, URIRef
    from rdflib.namespace import OWL, RDF, RDFS

    validate_policy(RULES, BINDINGS, REFERENCE)
    for ns in ("urn:hc16:", "https://example.org/esi/finance#"):
        g.remove((URIRef(ns + "securedBy"), None, None))
    g.parse(data=KNOWLEDGE["bank.ttl"], format="turtle")
    g.parse(data=POLICY, format="turtle")

    def iri(k):
        return URIRef(BASE + k)

    roles = BINDINGS["roleEndpoints"]
    for key, name in BINDINGS["rolesRdf"].items():
        domain, target = roles[key]
        require(
            set(g.objects(iri(name), RDFS.domain)) == {iri(domain)}
            and set(g.objects(iri(name), RDFS.range)) == {iri(target)},
            "wrong role endpoints",
        )
        require((iri(name), RDF.type, OWL.ObjectProperty) in g, "missing borrower role")
    for table, kind, column, target, path in bindings():
        prop = URIRef(path)
        require(
            column in FIELDS[table]
            and set(g.objects(prop, RDFS.domain)) == {iri(kind)}
            and set(g.objects(prop, RDFS.range)) == {iri(target)},
            "missing or conflicting relationship",
        )
    for section, settings in RULES["rules"].items():
        node = iri("rule." + section)
        g.add((node, RDF.type, iri("BusinessRule")))
        g.add((node, iri("governedBy"), iri("edition")))
        for key, value in settings.items():
            g.add(
                (
                    node,
                    iri("parameter." + key),
                    Literal(
                        canonical(value) if isinstance(value, (list, dict)) else value
                    ),
                )
            )
    for key, m in RULES["measures"].items():
        node = iri("measure." + key)
        require((iri(m["term"]), RDF.type, OWL.Class) in g, "undefined business term")
        g.add((node, RDF.type, iri("BusinessMeasure")))
        g.add((node, iri("measures"), iri(m["term"])))
        g.add((node, RDFS.label, Literal(key)))
        for section in m["applies"].split():
            g.add((node, iri("appliesRule"), iri("rule." + section)))
        for field, value in m.items():
            g.add((node, iri(field), Literal(value)))
    for key, value in RULES.items():
        if key not in ("measures", "rules", "reports"):
            g.add(
                (
                    iri("edition"),
                    iri(key),
                    Literal(
                        canonical(value) if isinstance(value, (list, dict)) else value
                    ),
                )
            )
    g.add((iri("model"), OWL.versionInfo, Literal(VERSION)))
    g.add((iri("policy"), iri("binding"), Literal(VERSION)))
    policy_terms()


def policy_terms():
    from rdflib import Graph, URIRef

    expected = Graph().parse(data=POLICY, format="turtle")
    subject = BASE + "policy"
    rules = {
        str(p).removeprefix(BASE): str(o)
        for p, o in expected.predicate_objects(URIRef(subject))
        if str(p).startswith(BASE)
    }
    require(
        len(rules)
        == sum(
            1
            for p, _ in expected.predicate_objects(URIRef(subject))
            if str(p).startswith(BASE)
        )
        and rules["reservedUse"] in RULES["uses"]
        and rules["bankBasis"] in RULES["limit"]["basis"]
        and int(rules["horizonDays"]) > 0
        and 0 < int(rules["confidenceBP"]) <= 10000,
        "unsupported policy terms",
    )
    require(
        set(rules)
        == {
            "providerRole",
            "beneficiaryRole",
            "inbound",
            "component",
            "bank",
            "location",
            "securityBasis",
            "securityOrder",
            "reservedUse",
            "bankBasis",
            "jointBasis",
            "controlRule",
            "listRule",
            "connectedRule",
            "nettingBasis",
            "portfolioModel",
            "confidenceBP",
            "horizonDays",
        }
        and all(rules.values())
        and rules["securityOrder"] == "senior-first"
        and rules["reservedUse"] == RULES["rules"]["capacity"]["reserved"]
        and rules["jointBasis"] == RULES["reports"]["credit"]["Shared loans"][1][2]
        and rules["location"] in RULES["location"]
        and set(RULES["limit"]["membership"])
        == {rules[k] for k in ["controlRule", "listRule", "connectedRule"]},
        "missing or unsupported policy term",
    )
    rules["binding"] = VERSION
    return rules


def read_policy(graph):
    subject = BASE + "policy"
    rules = policy_terms()
    rows = graph.run(f"""SELECT ?s ?r ?o WHERE {{ GRAPH <urn:hc16:ontology> {{
      VALUES ?s {{ <{subject}> }}
      ?s ?r ?o . FILTER(STRSTARTS(STR(?r), "{BASE}"))
    }} }}""")
    active = {p.removeprefix(BASE): v for s, p, v in rows if s == subject}
    require(
        active == rules and len(rows) == len(active),
        "missing or conflicting policy edition",
    )
    return active
