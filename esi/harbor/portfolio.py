"""Read each system at request time under a dedicated whole-book grant."""

import json

from .book_classification import classify
from .book_finance import result, value_book
from .book_graph import POLICY, projection, query_book
from .book_source import (
    KEYS,
    SNAPSHOT,
    TABLES,
    BookSource,
    ensure,
    fingerprints,
    links_from_index,
)
from .graph import Fuseki
from .source import digest, sha

SEGMENT = "europe_manufacturing_below_investment_grade"


def definition():
    return {
        "policy": digest(POLICY),
        "snapshot": SNAPSHOT,
        "segment": SEGMENT,
        "source": TABLES,
        "keys": {k: list(v) for k, v in KEYS.items()},
        "grain": ["source", "type", "instrument_key", "close"],
        "currency": "USD",
        "denominator": "entire_registered_corporate_book",
        "binding": "esi.harbor.portfolio.calculate",
    }


def calculate(data, links, catalog, pairs, policy, audit):
    # Freeze the full book before applying any root attributes.
    instruments = value_book(data, links, audit)
    owners, decisions = classify(data, catalog, pairs, links, policy, audit)
    return result(instruments, owners, decisions, audit)


class Portfolio:
    definition = staticmethod(definition)

    def __init__(self, folder, manifest, secret):
        self.folder = folder
        self.manifest = manifest
        self.graph = Fuseki(manifest["graph"], secret)
        ensure(manifest["definition"] == self.definition(), "Portfolio policy drift")
        self.verify()

    def verify(self):
        ensure(
            sha(self.folder / "resolution.sqlite") == self.manifest["index"]
            and sha(self.folder / "manifest.json") == self.manifest["manifest"],
            "Portfolio release drift",
        )

    def ready(self):
        self.verify()
        rows = self.graph.query(
            "book", "SELECT ?id WHERE { GRAPH h:version { h:release h:id ?id } }", {}
        )
        ensure(rows == [{"id": self.graph.graph}], "Portfolio graph version mismatch")

    def analyze(self, audit):
        self.ready()
        meta = json.loads((self.folder / "manifest.json").read_text())
        with BookSource(self.folder).open() as db:
            data = db.collect(audit)
        ensure(fingerprints(data) == meta["tables"], "Portfolio native source drift")
        links = links_from_index(self.folder, data)
        audit.update(
            snapshot=SNAPSHOT,
            policy=POLICY["release"],
            graph_id=self.graph.graph,
            index_hash=self.manifest["index"],
            identities=[
                dict(directory=d, key=i, **r) for (d, i), r in sorted(links.items())
            ],
            inventory={t: rows for t, rows in data.items() if t.endswith("_register")},
            reviews=data["ratings"],
            review_events=data["review_events"],
            rates=data["fx"],
        )
        catalog, pairs = query_book(
            self.graph, projection(data, links, self.manifest["index"]), audit
        )
        out = calculate(data, links, catalog, pairs, POLICY, audit)
        self.verify()
        return out
