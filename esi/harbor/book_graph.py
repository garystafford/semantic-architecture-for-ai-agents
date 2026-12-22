"""Publish source assertions and reference hierarchies. Only Jena supplies control pairs."""

import json
from collections import defaultdict
from datetime import date, datetime, timezone

from pyshacl import validate
from rdflib import RDF, Dataset, Graph, Literal, Namespace

from ..semantic import E, node
from .book_source import ensure, unique
from .graph import party, paths
from .inventory import projected
from .release import disposition
from .source import DAY, HERE, canonical, digest

H = Namespace("urn:harbor:")
POLICY = json.loads((HERE / "book_policy.json").read_text())
TYPES = {
    "Party": "parties",
    "Edge": "ownership",
    "Registration": "registrations",
    "Activity": "activities",
    "Disclosure": "disclosures",
    "Identity": "identities",
    "Code": "codes",
}


def known(recorded, policy):
    def utc(value):
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        ensure(dt.tzinfo is not None, "Unknown timezone")
        return dt.astimezone(timezone.utc)

    return utc(recorded) <= utc(policy["cutoff"])


def active(r, policy):
    start, end = date.fromisoformat(r["valid_from"]), r["valid_until"]
    ensure(not end or date.fromisoformat(end) >= start, "Invalid effective interval")
    return (
        r["valid_from"] <= DAY
        and (not end or DAY <= end)
        and known(r["recorded_at"], policy)
    )


def codes(policy):
    rows = []
    for scheme, meta in policy["scales"].items():
        for parent, children in meta["parents"].items():
            for code in children:
                rows.append(
                    {
                        "_id": scheme + "-" + code,
                        "scheme": scheme,
                        "code": code,
                        "parent": parent,
                        "owner": meta["owner"],
                        "source": meta["source"],
                        "approved": True,
                        "valid_from": "2025-01-01",
                        "valid_until": "",
                        "recorded_at": "2025-01-01T00:00:00Z",
                        "close": DAY,
                        "release": policy["release"],
                    }
                )
    ensure(len(unique(rows, "scheme", "code")) == len(rows), "Duplicate mapping")
    return rows


def projection(data, links, index_hash, policy=POLICY):
    catalog = {
        name: [dict(r) for r in data[name]]
        for name in ("registrations", "activities", "disclosures")
    }
    catalog["parties"] = [projected("parties", r) for r in data["parties"]]
    ids = set(unique(catalog["parties"], "_id"))
    edges = catalog["ownership"] = []
    for r in data["ownership"]:
        ensure({r["holder"], r["investee"]} <= ids, "Missing control endpoint")
        edges.append({**r, "disposition": disposition(r)})
    for name in ("registrations", "activities", "disclosures"):
        for r in catalog[name]:
            ensure(
                r["party"] in ids and r.get("evidence") and r["_id"],
                "Unsupported KYC assertion",
            )
            if name != "disclosures":
                active(r, policy)
    catalog["codes"] = codes(policy)
    catalog["identities"] = []
    for (d, i), r in links.items():
        if r["status"] == "matched":
            ensure(r["party"] in ids, "Unknown accepted party")
            catalog["identities"].append(
                {
                    "_id": i,
                    "directory": d,
                    "party": r["party"],
                    "reason": r["reason"],
                    "policy": index_hash,
                }
            )
    for name, rows in catalog.items():
        fields = ["directory", "_id"] if name == "identities" else ["_id"]
        ensure(len(unique(rows, *fields)) == len(rows), "Repeated assertion")
        rows.sort(key=canonical)
    return catalog


def serialize(catalog, filename):
    ds = Dataset()
    for name in ("finance", "fibo"):
        ds.graph(H.ontology).parse(HERE.parent / (name + ".ttl"), format="ttl")
    shapes = Graph().parse(HERE / "publish.ttl", format="ttl")
    shapes.parse(HERE / "portfolio.ttl", format="ttl")
    for kind, table in TYPES.items():
        g = ds.graph(H[kind])
        for r in catalog[table]:
            subject = (
                node("entity", r["_id"])
                if kind == "Party"
                else H[kind + ":" + digest(r)]
            )
            g.add((subject, RDF.type, H[kind]))
            for field, value in r.items():
                if field in {"party", "holder", "investee"}:
                    obj = node("entity", value)
                else:
                    obj = Literal(
                        canonical(value) if isinstance(value, list) else value
                    )
                g.add((subject, H[field], obj))
            if kind == "Party":
                ds.graph(H.active).add(
                    (
                        subject,
                        RDF.type,
                        E.GroupParent if r["is_parent"] else E.LegalEntity,
                    )
                )
            if (
                kind == "Edge"
                and r["disposition"] == "active"
                and not r.get("disputed")
            ):
                ds.graph(H.active).add(
                    (
                        node("entity", r["holder"]),
                        E.controlsDirectly,
                        node("entity", r["investee"]),
                    )
                )
        ensure(validate(g, shacl_graph=shapes)[0], "Publication SHACL: " + kind)
    ds.serialize(destination=filename, format="nquads")


def query_book(graph, expected, audit):
    # Read the actual named graphs. No cached memberships or producer-side labels.
    types = " ".join("h:" + k for k in TYPES)
    rows = graph.query(
        "book",
        f"""SELECT ?kind ?id ?field ?value WHERE {{
      VALUES ?kind {{ {types} }}
      GRAPH ?kind {{ ?id ?field ?value . FILTER(STRSTARTS(STR(?field),"urn:harbor:")) }}
    }}""",
        audit,
    )
    groups = defaultdict(dict)
    for row in rows:
        kind = row["kind"].removeprefix(str(H))
        field = row["field"].removeprefix(str(H))
        item = groups[kind, row["id"]]
        ensure(field not in item, "Conflicting graph field")
        val = row["value"]
        if field in ("party", "holder", "investee"):
            val = party(val)
        elif field in (
            "is_parent",
            "aliases",
            "edges",
            "stake_bp",
            "approved",
            "disputed",
        ):
            val = json.loads(val)
        item[field] = val
    catalog = {t: [] for t in TYPES.values()}
    for (kind, _), record in groups.items():
        catalog[TYPES[kind]].append(record)
    for records in catalog.values():
        records.sort(key=canonical)
    ensure(catalog == expected, "Portfolio graph and native release disagree")
    rows = graph.query(
        "membership",
        f"SELECT DISTINCT ?parent ?child WHERE {{ ?parent <{E.controls}> ?child }}",
        audit,
    )
    pairs = {(party(r["parent"]), party(r["child"])) for r in rows}
    return catalog, pairs


def structure(catalog, pairs, policy, audit):
    parties = unique(catalog["parties"], "_id")
    incoming = defaultdict(set)
    excluded = defaultdict(dict)
    explained = audit["parent_explanations"] = {}
    parents = defaultdict(set)
    edges = []
    issues = defaultdict(list)
    for x, y in pairs:
        ensure(x in parties and y in parties, "Foreign inferred party")
        parents[y].add(x)
        if x == y:
            issues[x].append("cycle")
    for row in catalog["ownership"]:
        x, y = row["holder"], row["investee"]
        incoming[y].add(row["_id"])
        if row["disposition"] != "active":
            if not row.get("disputed") and row["disposition"] in {
                "minority",
                "expired",
            }:
                excluded[y][row["_id"]] = row["disposition"]
            continue
        if row.get("disputed"):
            for k in (x, y):
                issues[k].append("disputed_control")
            continue
        ensure((x, y) in pairs, "Missing direct inference")
        edges.append(row)
    declarations = defaultdict(list)
    for r in catalog["disclosures"]:
        if r["as_of"] == DAY and known(r["recorded_at"], policy):
            declarations[r["party"]].append(r)
    roots = set()
    for k, p in parties.items():
        ds = declarations[k]
        if (
            len(ds) != 1
            or sorted(incoming[k]) != sorted(ds[0]["edges"])
            or not ds[0].get("source")
        ):
            issues[k].append("unverified_ancestry")
            continue
        is_root = not parents[k]
        if ds[0]["status"] != ("none" if is_root else "complete"):
            issues[k].append("conflicting_disclosure")
            continue
        if is_root != p["is_parent"]:
            # A historical group designation is insufficient. Require the close
            # attestation AND an exclusion for every listed relationship.
            if not (
                is_root
                and ds[0].get("evidence")
                and incoming[k]
                and incoming[k] == excluded[k].keys()
            ):
                issues[k].append("conflicting_disclosure")
                continue
            explained[k] = {"attestation": ds[0]["_id"], "excluded": excluded[k]}
        if is_root:
            roots.add(k)
    owners = {}
    for k in parties:
        candidates = ({k} | parents[k]) & roots
        if len(candidates) != 1:
            issues[k].append("multiple_roots" if candidates else "no_confirmed_root")
        else:
            owners[k] = next(iter(candidates))
    # Mark the full affected components using the already inferred relation.
    # This set can only exclude parties, never add members to a group.
    quarantine = set(issues)
    while True:
        affected = quarantine | {
            k for x, y in pairs if x in quarantine or y in quarantine for k in (x, y)
        }
        if affected == quarantine:
            break
        quarantine = affected
    owners = {k: r for k, r in owners.items() if k not in quarantine}
    roots -= quarantine
    audit["quarantined"] = sorted(quarantine)
    audit["structural_issues"] = dict(issues)
    audit["paths"] = {}
    groups = defaultdict(set)
    scoped = defaultdict(list)
    for k, root in owners.items():
        groups[root].add(k)
    for edge in edges:
        scoped[owners.get(edge["holder"])].append(edge)
    for root in sorted(roots):
        audit["paths"][root] = paths(root, groups[root], scoped[root])
    return roots, owners
