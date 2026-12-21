"""Positive OWL 2 RL fragment compiled over request-local facts.
The only entailment templates are prp-spo1, prp-trp and prp-spo2 for the
properties declared here. Open-world missing evidence never asserts a negative.
"""

import polars as pl
from rdflib import Graph, Namespace, RDFS, OWL, RDF
from owlrl import DeductiveClosure, OWLRL_Semantics
from functools import lru_cache
from .relations import graph, REFS
from .contract import Invalid

NS = Namespace("urn:harbor:42:")
ONTOLOGY = """@prefix : <urn:harbor:42:> .
@prefix owl: <http://www.w3.org/2002/07/owl#> .
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
:controlsDirectly rdfs:subPropertyOf :controls .
:controls a owl:TransitiveProperty .
:backs owl:propertyChainAxiom (:issues :covers :owedBy) .
:sharesSecurity owl:propertyChainAxiom (:securedBy :pledgedTo) .
:hasPartner owl:propertyChainAxiom (:reportsAlias :denotes) .
"""
MAPPINGS = {
    "ownership": "holder controlsDirectly investee for active control rights",
    "support": "provider_id issues contract_id, contract_id covers line_id",
    "lines": "line_id owedBy borrower_id",
    "liens": "line_id securedBy asset_ref",
    "security": "asset_ref pledgedTo trade_id",
    "flows": "cif reportsAlias alias_id",
    "commercial": "alias_id denotes external_id with a stated economic role",
}


@lru_cache
def schema():
    g = Graph().parse(data=ONTOLOGY, format="turtle")
    DeductiveClosure(OWLRL_Semantics).expand(g)
    if (NS.controlsDirectly, RDFS.subPropertyOf, NS.controls) not in g or (
        NS.controls,
        RDF.type,
        OWL.TransitiveProperty,
    ) not in g:
        raise Invalid("control rules incomplete")
    return {
        str(p).split(":")[-1]: [str(x).split(":")[-1] for x in g.items(chain)]
        for p, chain in g.subject_objects(OWL.propertyChainAxiom)
        if str(p).startswith(str(NS))
    }


def infer(tables, day):
    chains = schema()
    out = {}
    if "ownership" in tables:
        facts = tables["ownership"].filter(
            (pl.col("right") == "control")
            & (pl.col("valid_from") <= day)
            & ((pl.col("valid_until") == "") | (pl.col("valid_until") >= day))
        )
        out["controls"] = graph(facts, "holder", "investee", "closure").with_columns(
            pl.lit(day).alias("as_of")
        )

    def edges(t, a, b):
        return tables[t].select(a, b, REFS)

    for rel, (l, r, key, src, dst) in {
        "backs": ("support", "lines", "line_id", "provider_id", "borrower_id"),
        "sharesSecurity": ("liens", "security", "asset_ref", "line_id", "trade_id"),
        "hasPartner": ("flows", "commercial", "alias_id", "cif", "external_id"),
    }.items():
        if l not in tables or r not in tables or rel not in chains:
            continue
        left = tables[l]
        right = tables[r]
        cols = [src, key, REFS]
        if rel == "backs":
            left = left.filter(
                (pl.col("valid_from") <= day) & (pl.col("valid_until") >= day)
            )
            cols.append("contract_id")
        elif rel == "sharesSecurity":
            left = left.filter(pl.col("as_of") == day)
            right = right.filter(pl.col("as_of") == day)
        else:
            left = left.filter(pl.col("event_date") <= day)
            cols.extend(["event_date", "role"])
        joined = left.select(*cols).join(
            right.select(key, dst, pl.col(REFS).alias("__other")), on=key
        )
        out[rel] = joined.with_columns(
            pl.concat_list(REFS, "__other").alias(REFS), pl.lit(day).alias("as_of")
        ).drop("__other")
    return out
