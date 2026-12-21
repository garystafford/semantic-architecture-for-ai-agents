"""OWL RL over only the native facts obtained within this conversation."""

from importlib.metadata import version
from time import monotonic
from owlrl import DeductiveClosure, OWLRL_Semantics
from rdflib import Graph, Namespace, URIRef, OWL, RDF, RDFS
from .contract import ROOT, DAY, Halt, active, digest, SOURCE

E = Namespace("https://example.org/esi/finance#")
BASE = "urn:n41:"


def node(v):
    return URIRef(BASE + v)


def label(v):
    return str(v).removeprefix(BASE)


def load():
    if version("owlrl") != "7.6.2" or version("rdflib") != "7.6.0":
        raise Halt("OWL version drift")
    g = Graph()
    for path in ("esi/finance.ttl", "esi/fibo.ttl", "evals/study4_v41/network.ttl"):
        g.parse(ROOT / path, format="turtle")
    return g


def inspect(g, role):
    return {
        "definitions": [
            (ROOT / p).read_text()
            for p in ("esi/finance.ttl", "esi/fibo.ttl", "evals/study4_v41/network.ttl")
        ],
        "mapping": "Dated control rights map to separate direct control properties for 2024 and 2025 closes. Current guarantees link the confirmed guarantor to the contract, covered facility and confirmed borrower. Support is between legal entities. Paths are restricted to evidence already retrieved. Missing edges cannot establish independence.",
    }


def assertions(records, links, role):
    facts = {}
    for ref, r in records.items():
        t = ref.split(":")[0]
        role.table(t)
        if t == "parties":
            facts[node(r["_id"]), RDF.type, E.LegalEntity] = [ref]
        if (
            t == "ownership"
            and {"holder", "investee", "right", "valid_from", "valid_until"} <= r.keys()
        ):
            for day, p in (
                (DAY, E.controlsDirectly),
                ("2024-12-31", E.controlledDirectlyAtPriorClose),
            ):
                if r["right"] == "control" and r["valid_from"] <= day <= (
                    r["valid_until"] or "9999-12-31"
                ):
                    facts[node(r["holder"]), p, node(r["investee"])] = [ref]
        if t == "lines" and r["as_of"] == DAY:
            bid = r.get("borrower_id")
            k = links.get(("borrowers", bid))
            if k:
                facts[node(r["line_id"]), E.owedBy, node(k)] = [
                    ref,
                    "id:borrowers:" + bid,
                ]
        if (
            t == "guarantees"
            and {
                "covered_line_id",
                "guarantor_borrower_id",
                "valid_from",
                "valid_until",
            }
            <= r.keys()
            and active(r)
        ):
            provider = r["guarantor_borrower_id"]
            k = links.get(("borrowers", provider))
            contract = node(r["guarantee_id"])
            facts[contract, E.covers, node(r["covered_line_id"])] = [ref]
            if k:
                facts[node(k), E.underwrites, contract] = [
                    ref,
                    "id:borrowers:" + provider,
                ]
    return facts


def validate(g, facts, closure):
    results = []

    def check(p, paths, axiom):
        actual = {
            (s, o) for s, o in closure.subject_objects(p) if str(s).startswith(BASE)
        }
        if actual != set(paths):
            raise Halt("missing or unsupported OWL result")
        for s, o in sorted(actual):
            results.append(
                dict(
                    id=f'{p.split("#")[-1]}:{label(s)}:{label(o)}',
                    rows=list(dict.fromkeys(paths[s, o])),
                    axioms=[axiom],
                )
            )

    for direct, rel in [
        (E.controlsDirectly, E.controls),
        (E.controlledDirectlyAtPriorClose, E.controlledAtPriorClose),
    ]:
        paths = {(s, o): refs for (s, p, o), refs in facts.items() if p == direct}
        while True:
            extra = {
                (s, z): l + r
                for (s, m), l in paths.items()
                for (y, z), r in paths.items()
                if m == y and (s, z) not in paths
            }
            if not extra:
                break
            paths.update(extra)
        check(rel, paths, "subPropertyOf + transitive control")
    covers = {s: (o, r) for (s, p, o), r in facts.items() if p == E.covers}
    owners = {s: (o, r) for (s, p, o), r in facts.items() if p == E.owedBy}
    paths = {}
    for (s, p, c), refs in facts.items():
        if p != E.underwrites:
            continue
        line, src = covers[c]
        if line in owners:
            k, support = owners[line]
            paths[s, k] = refs + src + support
    check(E.providesSupportTo, paths, "underwrites / covers / owedBy")
    return results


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
