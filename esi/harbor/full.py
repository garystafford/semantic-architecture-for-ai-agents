"""Phase 7. Full-scope computation with a private, request-specific evidence stream."""

import gzip
from collections import Counter, defaultdict
from pathlib import Path
from time import monotonic

from .book_classification import classify
from .book_finance import result
from .book_graph import POLICY
from .book_source import TABLES, ensure
from .full_finance import contributions
from .full_graph import catalog_at_close, identities
from .full_source import FULL, FullSource
from .portfolio import Portfolio, definition
from .source import canonical, sha


def full_definition():
    return {
        **definition(),
        "snapshot": FULL,
        "binding": "esi.harbor.full.FullPortfolio.analyze",
        "groups": 25000,
        "fingerprint": "sorted-sha256-multiset-v1",
    }


def components(quarantined, edges):
    # Count isolated exceptions only. Never use this for scope inclusion.
    remaining = set(quarantined)
    adjacency = defaultdict(set)
    for edge in edges:
        x, y = edge["holder"], edge["investee"]
        if edge["disposition"] == "active" and x in remaining and y in remaining:
            adjacency[x].add(y)
            adjacency[y].add(x)
    n = 0
    while remaining:
        n += 1
        stack = [remaining.pop()]
        while stack:
            new = adjacency[stack.pop()] & remaining
            stack.extend(new)
            remaining -= new
    return n


def roots(db, links, graph, audit, save):
    catalog, pairs = catalog_at_close(db, graph, audit)
    data = {}
    for t in ("ratings", "review_events"):
        rows = data[t] = list(db.rows(t, audit))
        for r in rows:
            save(t, r)
    owners, status = classify(data, catalog, pairs, links, POLICY, audit)
    ensure(
        len(owners) + len(audit["quarantined"]) == audit["parties"],
        "Unreconciled parties",
    )
    coverage = {
        "parties": audit["parties"],
        "source_parent_flags": sum(p["is_parent"] for p in catalog["parties"]),
        "explained_parent_flags": len(audit["parent_explanations"]),
        "confirmed_roots": len(status),
        "standalone_roots": sum(len(v) == 1 for v in audit["paths"].values()),
        "unresolved_components": components(audit["quarantined"], catalog["ownership"]),
        "ownership": audit["edges"],
        "directory_decisions": audit["identities"],
        "review_issues": dict(
            Counter(
                v["review_issue"]
                for v in audit["classification"].values()
                if v["review_issue"]
            )
        ),
        "unresolved_reviews": len(audit["unresolved_reviews"]),
        "unbounded_reviews": sum(
            not candidates for _, candidates in audit["unresolved_reviews"]
        ),
    }
    for name in ["paths", "classification", "parent_explanations"]:
        for k, v in audit.pop(name).items():
            save(name, [k, v])
    for row in audit.pop("unresolved_reviews"):
        save("unresolved_review", row)
    return owners, status, coverage


class FullPortfolio(Portfolio):
    @staticmethod
    def definition():
        return full_definition()

    def analyze(self, audit):
        start = monotonic()
        self.ready()
        path = Path("/audit") / (audit["request"] + ".jsonl.gz")
        audit.update(
            snapshot=FULL,
            policy=POLICY["release"],
            graph_id=self.graph.graph,
            index_hash=self.manifest["index"],
            evidence=path.name,
        )
        times = audit["elapsed_seconds"] = {}
        with (
            FullSource(self.folder).open() as db,
            gzip.open(path, "xt", compresslevel=1) as f,
        ):

            def save(kind, record):
                f.write(canonical([kind, record]) + "\n")

            links = identities(db, self.graph, audit, save)
            times["directories"] = monotonic() - start
            owners, decisions, coverage = roots(db, links, self.graph, audit, save)
            times["through_classification"] = monotonic() - start
            money = Counter()
            counts = Counter()

            def record(entry):
                save("contribution", entry)
                if entry["classification"] == "unknown":
                    why = (
                        "unconfirmed_identity_or_ancestry"
                        if not entry["root"]
                        else "unclassified_root"
                    )
                    counts[why] += 1
                    if entry["components"] is not None:
                        money[why] += sum(entry["components"].values())

            # Every register is traversed irrespective of the decisions above.
            rows = contributions(db, links, audit, save)
            report = result(
                rows, owners, decisions, audit, snapshot=FULL, record=record
            )
            ensure(
                sum(money.values()) == report["known_usd"]["unknown"],
                "Unbalanced exceptions",
            )
            ensure(
                Counter(n["table"] for n in audit["native"])
                == Counter(db.prefix + t for t in TABLES),
                "Incomplete source reads",
            )
            for key in ("root_totals", "collateral"):
                save(key, audit.pop(key))
            coverage.update(
                generated_groups=db.meta["groups"],
                excluded_historical_marks=audit["excluded_marks"],
                unallocated_usd=dict(money),
                unallocated_instruments=dict(counts),
            )
        self.verify()
        audit["evidence_sha256"] = sha(path)
        times["total"] = monotonic() - start
        return {**report, "coverage": coverage}
