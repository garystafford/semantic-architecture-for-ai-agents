"""Temporal graph queries. Named graphs contain asserted direct edges only."""

import csv
import io

from .contract import active, digest, edition, reference, require
from .edition import current

E = "https://example.org/esi/finance#"
H = "urn:hc16:"


def edge_context(name, row):
    from urllib.parse import quote

    return (
        H + name + ":assertion:" + quote(row["edge"] + "/" + row["recorded"], safe="")
    )


class Assertions(list):
    """Carry assertion IDs to the SPARQL dataset without materializing closures."""

    def __init__(self, rows):
        self.assertions = rows
        super().__init__(sorted({(r["holder"], r["investee"]) for r in rows}))


def direct(rows, day, cut):
    import os

    if os.getenv("HARBOR_OPERATIONAL") == "1":
        return Assertions(
            [
                r
                for r in rows
                if active(r, day, cut)
                and all(r[k] == v for k, v in current["control"].items())
            ]
        )
    return sorted(
        {
            (r["holder"], r["investee"])
            for r in rows
            if active(r, day, cut)
            and all(r[k] == v for k, v in current["control"].items())
        }
    )


def graphname(name, part, pairs):
    return f"{H}{name}:{part}:{digest(pairs)}"


def query(client, key, version, q, audit):
    from . import telemetry

    with telemetry.read("graph", "fuseki"):
        return _query(client, key, version, q, audit)


def _query(client, key, version, q, audit):
    res = client.post(
        "/ontology/query",
        data={"query": q},
        headers={"X-Graph-Key": key, "X-Graph-Release": version, "Accept": "text/csv"},
    )
    res.raise_for_status()
    require(res.headers.get("X-Graph-Release") == version, "graph binding")
    result = list(csv.reader(io.StringIO(res.text)))
    require(result and result[0] == ["s", "r", "o"], "unexpected graph result")
    audit.append(["Fuseki", q, len(result) - 1, digest(result)])
    return [(a.removeprefix(H), r, b.removeprefix(H)) for a, r, b in result[1:]]


class Graph:
    def __init__(self, client, key, version, audit):
        self.client = client
        self.key = key
        self.version = version
        self.audit = audit

    def run(self, q):
        return query(self.client, self.key, self.version, q, self.audit)

    def reference(self, day):
        rows = self.run(
            f"SELECT ?s ?r ?o WHERE {{ GRAPH <{H}reference:{edition(day)}> {{?s ?r ?o}} }}"
        )
        result = {k: {} for k in reference(day)}
        for k, r, v in rows:
            typ = r.removeprefix(H)
            result[typ][k.split(":")[-1]] = v
        require(result == reference(day), "unmapped or stale reference edition")
        return result

    def scope(self, name, part, pairs, links):
        context = (
            "live" if isinstance(pairs, Assertions) else graphname(name, part, pairs)
        )
        q = f"""PREFIX e: <{E}>
        SELECT ?s ?r ?o WHERE {{
         {{GRAPH <{context}> {{?s e:controlsDirectly ?o}} BIND("direct" AS ?r)}}
         UNION {{GRAPH <{H}ontology> {{e:controls a <http://www.w3.org/2002/07/owl#TransitiveProperty> .
           e:controlsDirectly <http://www.w3.org/2000/01/rdf-schema#subPropertyOf> e:controls}}
           GRAPH <{context}> {{?s e:controlsDirectly+ ?o}} BIND("control" AS ?r)}}
         UNION {{GRAPH <{H}{name}:{part}> {{?s <{H}resolvedTo> ?o}} BIND("accepted" AS ?r)}}
        }}"""
        if isinstance(pairs, Assertions):
            graphs = sorted({edge_context(name, r) for r in pairs.assertions})
            sources = " ".join("FROM <" + uri + ">" for uri in graphs)
            sources += f" FROM NAMED <{H}ontology> FROM NAMED <{H}{name}:{part}> "
            from .directory import match_notice
            from .operational import revisions, selection

            snap = selection.get()
            if snap:
                for event in revisions(
                    [
                        r
                        for r in snap["events"]
                        if r["change"] == "identity" and r["values"]["party"]
                    ]
                ):
                    uri, _, _ = match_notice(name, event)
                    sources += f" FROM NAMED <{uri}> "
                    q = (
                        q.rsplit("}", 1)[0]
                        + f' UNION {{ GRAPH <{uri}> {{?s <{H}resolvedTo> ?o}} BIND("accepted" AS ?r)}} }}'
                    )
            q = q.replace("WHERE", sources + "WHERE").replace("GRAPH <live> ", "")
        rows = self.run(q)
        require(
            set(pairs) == {(s, o) for s, r, o in rows if r == "direct"},
            "unpublished edge context",
        )
        require(
            links == {(s, o) for s, r, o in rows if r == "accepted"},
            "identity graph mismatch",
        )
        return {(s, o) for s, r, o in rows if r == "control"}
