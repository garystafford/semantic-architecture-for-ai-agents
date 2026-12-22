"""Reconcile the published assertions with the entire native close and accepted index."""

import csv
import hashlib
import json
from collections import Counter
from contextlib import closing

from ..enterprise.resolve import open_index
from ..enterprise.schema import PARTIES
from ..semantic import E
from .book_graph import POLICY, TYPES, codes
from .book_source import ensure
from .graph import PREFIX, party
from .release import disposition
from .source import canonical

# Return only the bound fields used by this operation. The publication checks
# every assertion and the native fingerprint covers even non-projected fields.
FIELDS = {
    "Party": ("_id", "is_parent"),
    "Edge": ("_id", "holder", "investee", "disposition"),
    "Registration": ("_id", "party", "code"),
    "Activity": ("_id", "party", "scheme", "code", "designation"),
    "Disclosure": ("_id", "party", "status"),
    "Identity": ("_id", "directory", "party"),
    "Code": ("_id", "scheme", "code", "parent"),
}


def stream(graph, endpoint, query, fields, audit):
    log = {"dataset": endpoint, "query": query, "count": 0}
    audit.setdefault("sparql", []).append(log)
    h = hashlib.sha256()
    with graph.client.stream(
        "POST",
        f"/{endpoint}/query",
        headers={"Accept": "text/csv"},
        data={"query": PREFIX + query},
        timeout=300,
    ) as res:
        res.raise_for_status()
        ensure(res.headers.get("X-Graph-Release") == graph.graph, "Graph changed")
        it = csv.reader(res.iter_lines(), strict=True)
        ensure(tuple(next(it)) == fields, "Unexpected SPARQL columns")
        for vals in it:
            h.update(canonical(vals).encode())
            log["count"] += 1
            yield dict(zip(fields, vals, strict=True))
    log["sha256"] = h.hexdigest()


def select(graph, kind, audit):
    fields = FIELDS[kind]
    patterns = " ; ".join(f"h:{name} ?{name}" for name in fields)
    q = (
        "SELECT "
        + " ".join("?" + f for f in fields)
        + f" WHERE {{ GRAPH h:{kind} {{ ?s {patterns} }} }}"
    )
    for r in stream(graph, "book", q, fields, audit):
        for field in ("holder", "investee", "party"):
            if field in r:
                r[field] = party(r[field])
        if kind == "Party":
            r["is_parent"] = json.loads(r["is_parent"])
        yield r


def identities(db, graph, audit, save):
    links = {}
    matched = set()
    with closing(open_index(db)) as index:
        for d, i, status, k, reason, candidates in index.execute(
            "SELECT directory,local_id,status,kyc,reason,candidates FROM decisions"
        ):
            ensure(
                d in PARTIES and bool(k) == (status == "matched"),
                "Invalid identity decision",
            )
            if k:
                matched.add((d, i))
            links[d, i] = {"status": status, "party": k}
            if d == "subjects" and not k:
                links[d, i]["candidates"] = [v["kyc"] for v in json.loads(candidates)]
            save("decision", [d, i, status, k, reason, json.loads(candidates)])
    remaining = set(links)
    for t, fields in PARTIES.items():
        for r in db.rows(t, audit):
            key = t, r[fields[0]]
            ensure(key in remaining, "Missing or repeated directory decision")
            remaining.remove(key)
    ensure(not remaining, "Extra directory decisions")
    audit["identities"] = dict(Counter(v["status"] for v in links.values()))
    for r in select(graph, "Identity", audit):
        key = r["directory"], r["_id"]
        ensure(
            key in matched and links[key]["party"] == r["party"], "Graph link mismatch"
        )
        matched.remove(key)
        links[key]["party"] = r["party"]
    ensure(not matched, "Missing accepted link")
    return links


def catalog_at_close(db, graph, audit):
    catalog = {}
    for kind, t in TYPES.items():
        if kind == "Identity":
            continue
        source = codes(POLICY) if t == "codes" else db.rows(t, audit)
        pending = {}
        for r in source:
            if t == "parties":
                r = {k: r[k] for k in FIELDS[kind]}
            if t == "ownership":
                r["disposition"] = disposition(r)
            ensure(r["_id"] not in pending, "Repeated KYC key")
            pending[r["_id"]] = r
        rows = catalog[t] = []
        for item in select(graph, kind, audit):
            row = pending.pop(item["_id"], None)
            ensure(
                row is not None and item.items() <= row.items(),
                "Graph mismatch: " + kind,
            )
            row.update(item)
            rows.append(row)
        ensure(not pending, "Missing assertions: " + kind)
    q = f"SELECT DISTINCT ?parent ?child WHERE {{ ?parent <{E.controls}> ?child }}"
    pairs = {
        (party(r["parent"]), party(r["child"]))
        for r in stream(graph, "membership", q, ("parent", "child"), audit)
    }
    audit["edges"] = dict(Counter(e["disposition"] for e in catalog["ownership"]))
    audit["parties"] = len(catalog["parties"])
    audit["inferred_pairs"] = len(pairs)
    return catalog, pairs
