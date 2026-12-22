"""Fixed SPARQL operations. Paths explain a returned set and cannot add members."""

import json
import re
from collections import defaultdict

import httpx

from ..semantic import E, node
from .release import POLICY, REFERENCE, disposition

PREFIX = "PREFIX h: <urn:harbor:>\n"
ENTITY = str(node("entity", ""))


def iri(key):
    if not re.fullmatch(r"K[A-F0-9]{16}", key):
        raise ValueError("Invalid party key")
    return f"<{ENTITY}{key}>"


def party(value):
    key = value.removeprefix(ENTITY)
    if iri(key) != f"<{value}>":
        raise ValueError("Unexpected graph identifier")
    return key


def paths(root, members, edges):
    incoming = defaultdict(list)
    for row in edges:
        if row["holder"] not in members or row["investee"] not in members:
            raise ValueError("Inference disagrees with assertions")
        incoming[row["investee"]].append(row)
    if incoming[root]:
        raise ValueError("Conflicting control")

    def explain(k, seen):
        if k in seen or k != root and not incoming[k]:
            raise ValueError("Unsupported membership")
        if k == root:
            return [[]]
        return [
            path + [row["_id"]]
            for row in incoming[k]
            for path in explain(row["holder"], seen | {k})
        ]

    return {k: explain(k, set()) for k in sorted(members)}


class Fuseki:
    def __init__(self, graph, secret, url="http://ontology:3030"):
        self.graph = graph
        self.client = httpx.Client(
            base_url=url,
            timeout=45,
            trust_env=False,
            headers={
                "X-Graph-Key": secret,
                "X-Graph-Release": graph,
                "Accept": "application/sparql-results+json",
            },
        )

    def query(self, endpoint, statement, audit):
        res = self.client.post(f"/{endpoint}/query", data={"query": PREFIX + statement})
        res.raise_for_status()
        if res.headers.get("X-Graph-Release") != self.graph:
            raise ValueError("Graph changed")
        rows = [
            {key: item["value"] for key, item in r.items()}
            for r in res.json()["results"]["bindings"]
        ]
        audit.setdefault("sparql", []).append(
            {"dataset": endpoint, "query": statement, "results": rows}
        )
        return [row.copy() for row in rows]

    def ready(self):
        if self.query(
            "facts", "SELECT ?id WHERE { GRAPH h:version { h:release h:id ?id } }", {}
        ) != [{"id": self.graph}]:
            raise ValueError("Unpublished graph")
        codes = self.query(
            "facts",
            "SELECT ?scheme ?code WHERE { GRAPH h:Code { ?c h:scheme ?scheme ; h:_id ?code } }",
            {},
        )
        if {(r["scheme"], r["code"]) for r in codes} != {
            (s, c) for s, codes in REFERENCE.items() for c in codes
        }:
            raise ValueError("Classification mismatch")

    def scope(self, root, reader, audit):
        results = self.query(
            "control",
            f"SELECT DISTINCT ?member WHERE {{ {iri(root)} <{E.controls}> ?member }}",
            audit,
        )
        members = {root} | {party(r["member"]) for r in results}
        values = " ".join(map(iri, sorted(members)))
        rows = self.query(
            "facts",
            f"""SELECT * WHERE {{ VALUES ?holder {{ {values} }}
          GRAPH h:Edge {{ ?edge h:holder ?holder ; h:investee ?investee ; h:_id ?_id ;
            h:right ?right ; h:stake_bp ?stake_bp ; h:valid_from ?valid_from ;
            h:valid_until ?valid_until ; h:disposition ?disposition }} }}""",
            audit,
        )
        active, excluded = [], []
        for r in rows:
            r.pop("edge")
            r["holder"] = party(r["holder"])
            r["investee"] = party(r["investee"])
            r["stake_bp"] = int(r["stake_bp"])
            d = r.pop("disposition")
            if d != disposition(r):
                raise ValueError("Invalid disposition")
            (active if d == "active" else excluded).append(r)
        reader.check("ownership", "holder", members, active + excluded)
        audit["paths"] = paths(root, members, active)
        rows = self.query(
            "facts",
            f"""SELECT * WHERE {{ VALUES ?p {{ {values} }}
          GRAPH h:Party {{ ?p h:_id ?_id ; h:legal_name ?legal_name ; h:aliases ?aliases ;
             h:registration ?registration ; h:jurisdiction ?jurisdiction ;
             h:industry ?industry ; h:is_parent ?is_parent }} }}""",
            audit,
        )
        parties = {}
        for p in rows:
            if party(p.pop("p")) != p["_id"]:
                raise ValueError("Wrong key")
            p["is_parent"] = {"True": True, "False": False}[p["is_parent"]]
            p["aliases"] = json.loads(p["aliases"])
            parties[p["_id"]] = p
        reader.check("parties", "_id", members, rows)
        if set(parties) != members or not parties[root]["is_parent"]:
            raise ValueError("Unknown parent")
        return parties, active, members, excluded

    def verify(self, members, links, audit):
        values = " ".join(map(iri, sorted(members)))
        rows = self.query(
            "facts",
            f"""SELECT ?directory ?local ?party ?reason ?policy WHERE {{
          VALUES ?party {{ {values} }} GRAPH h:Identity {{ ?link h:directory ?directory ;
          h:_id ?local ; h:party ?party ; h:reason ?reason ; h:policy ?policy }} }}""",
            audit,
        )
        actual = sorted(
            (r["directory"], r["local"], party(r["party"]), r["reason"], r["policy"])
            for r in rows
        )
        expected = sorted(
            (r["directory"], r["local_id"], r["kyc"], r["reason"], POLICY)
            for r in links
        )
        if actual != expected:
            raise ValueError("Identity mismatch")
