"""Public business definitions and typed identifiers shared by discovery and plan validation."""

from .contract import reference, require
from .edition import BINDINGS, REFERENCE

LABELS = REFERENCE["labels"]
ALIASES = REFERENCE["aliases"]


def dimensions(day):
    ref = reference(day)
    return {
        "country": sorted(ref["region"]),
        "region": sorted(set(ref["region"].values())),
        "band": sorted(set(ref["band"].values())),
        "activity": sorted(ref["section"]),
    }


def vocabulary(day):
    return {
        name: {c: LABELS.get(name, {}).get(c, c) for c in codes}
        for name, codes in dimensions(day).items()
    }


def code(field, value, day):
    codes = ["person", "company"] if field == "kind" else dimensions(day)[field]
    require(type(value) in (str, int), "classification code or public label required")
    label = " ".join(str(value).strip().casefold().replace("-", " ").split())
    if label.isdecimal() and field in ("activity", "region"):
        label = label.zfill(3 if field == "region" else 2)
    for c in codes:
        if (
            label in (c.casefold(), LABELS.get(field, {}).get(c, c).casefold())
            or ALIASES.get(field, {}).get(label) == c
        ):
            return c
    raise ValueError(
        "Unknown "
        + field
        + " for this edition. Choose a code from the published vocabulary."
    )


def aggregate_contract(day):
    return {
        "source": "groups",
        "select": {"gross": "$gross_usd"},
        "measures": {"gross": ["sum", "gross"]},
        "filter": "Optional single equality on one public dimension. Use text codes. No group_by, identifiers, individual details, ranking or additional expressions.",
        "dimensions": vocabulary(day),
    }


DEFINITIONS = REFERENCE["definitions"]
RELATIONS = REFERENCE["relations"]
_DOMAINS = BINDINGS["identifiers"]
ID_TYPES = {
    field: domain for domain, fields in _DOMAINS.items() for field in fields.split()
}


def identifier_domains(expr):
    if isinstance(expr, str) and expr.startswith("$"):
        domain = ID_TYPES.get(expr.rsplit(".", 1)[-1].lstrip("$"))
        return {domain} if domain else set()
    if isinstance(expr, list):
        op = expr[0]
        if op in ("coalesce", "if"):
            return set().union(
                *(identifier_domains(v) for v in expr[1 if op == "coalesce" else 2 :])
            )
        if op in ("first", "min", "max"):
            return identifier_domains(expr[3])
        if op in ("argmin", "argmax"):
            return identifier_domains(expr[4])
    return set()


def check_identifiers(args):
    domains = set().union(*(identifier_domains(v) for v in args))
    require(
        len(domains) <= 1,
        "Different identifier types cannot be compared. Use the resolved owner or the existing relationship. A nested sureties link already matches the obligor.",
    )
