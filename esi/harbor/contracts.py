"""The supported group contract. Derive the manifest from the executable adapters."""

from ..enterprise.store import FIELDS, LOOKUP, SOURCE

MEASURE = "gross_commitment_exposure"
AMOUNTS = {
    "accounts": "closing_minor",
    "lines": "committed_minor",
    "pledges": "appraised_minor",
    "sureties": "face_minor",
    "marks": "exposure_minor",
}
JOINS = {**LOOKUP, "pledges": "pledge_id", "parties": "_id", "fx": None}
KEYS = {table: [FIELDS[table][0]] for table in FIELDS}
KEYS.update(
    parties=["_id"],
    ownership=["_id"],
    marks=["trade_id", "mark_date"],
    fx=["ccy", "rate_date"],
)


def registry():
    return {
        "version": "harbor-group-v1.4",
        "mappings": {
            t: {
                "source": SOURCE[t],
                "key": key,
                "fields": list(FIELDS.get(t, ())),
                "join": JOINS.get(t),
                "minor_units": AMOUNTS.get(t),
            }
            for t, key in KEYS.items()
        },
        "servicing": {
            "accounts.loan_ref": "lines.servicing_ref",
            "cardinality": "many-to-one",
            "require": ["party", "currency"],
        },
        "scope": {
            "owner": "KYC",
            "source": "Jena controls",
            "grain": "distinct KYC ID",
        },
        "measures": {
            MEASURE: {
                "owner": "Finance",
                "binding": "esi.semantic.SemanticBank.analyze",
                "dimensions": ["group", "company", "close"],
                "unit": "whole USD",
                "components": ["drawn", "undrawn", "derivatives", "guarantees"],
                "incomplete": "matched subtotal only",
            },
            "limit_breach_usd": {
                "owner": "Risk",
                "grain": "parent at close",
                "binding": "esi.semantic.SemanticBank.analyze",
                "missing_limit": "withhold",
            },
            "projected_usage_usd": {
                "owner": "Risk",
                "grain": "authorized scenario",
                "binding": "esi.agent.project",
                "incomplete": "deny",
            },
        },
    }
