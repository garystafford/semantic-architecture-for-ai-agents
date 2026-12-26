"""Explainable record linkage. No access to generator labels or financial outcomes."""

import json
import re
import sqlite3
import unicodedata
from collections import Counter, defaultdict
from contextlib import closing
from datetime import date
from difflib import SequenceMatcher

from .schema import AS_OF, PARTIES

EXPAND = {
    "hldgs": "holdings",
    "svcs": "services",
    "intl": "international",
    "corp": "corporation",
    "logix": "logistics",
}
SUFFIXES = {
    "limited",
    "ltd",
    "inc",
    "plc",
    "pty",
    "pte",
    "gmbh",
    "sas",
    "bv",
    "ag",
    "sl",
}


def fold(s):
    return (
        unicodedata.normalize("NFKD", s.casefold()).encode("ascii", "ignore").decode()
    )


def clean(s):
    return re.sub("[^a-z0-9]", "", fold(s))


def canonical(s, rules=None):
    suffixes = rules["suffixes"] if rules else SUFFIXES
    expand = rules["expand"] if rules else EXPAND
    words = re.findall("[a-z0-9]+", fold(s))
    while words and words[-1] in suffixes:
        words.pop()
    return " ".join(expand.get(w, w) for w in words)


class Resolver:
    def __init__(self, companies, rules=None):
        self.rules = rules
        self.master = {}
        self.blocks = defaultdict(set)
        for r in companies:
            k = r["_id"]
            country = r["jurisdiction"]
            names = {
                canonical(s, self.rules) for s in [r["legal_name"], *r["aliases"]]
            } - {""}
            reg, tax, post = (
                clean(r["registration"]),
                clean(r["tax_id"]),
                clean(r["address"]["postal"]),
            )
            formed = r["incorporated"]
            self.master[k] = (
                country,
                names,
                reg,
                tax,
                post,
                formed,
                clean(r["address"]["city"]),
            )
            for field, value in [
                ("registration", (country, reg)),
                ("tax", tax),
                ("formed", (country, formed)),
                ("post", (country, post)),
            ]:
                if value and (not isinstance(value, tuple) or value[1]):
                    self.blocks[field, value].add(k)
            for name in names:
                self.blocks["name", (country, name)].add(k)

    def match(self, table, row, *, as_of=None):
        rules = self.rules or {}
        _, raw, cc, reg, tax, post, formed, city, updated = [
            row[f] for f in PARTIES[table]
        ]
        name = canonical(raw, self.rules)
        reg, tax, post, city = map(clean, [reg, tax, post, city])

        def block(field, v):
            return self.blocks.get((field, v), set())

        rh = block("registration", (cc, reg)) if reg else set()
        th = block("tax", tax) if tax else set()
        exact = block("name", (cc, name))
        context = block("formed", (cc, formed))
        postal = block("post", (cc, post))
        # Constrain fuzzy comparisons to a shared date or postcode.
        candidates = rh | th | exact | (context & postal)
        if formed and not (rh or th):
            candidates = candidates | context
        ranked = []
        for k in candidates:
            country, names, reg0, tax0, p0, f0, c0 = self.master[k]
            same_name = name in names
            if not same_name and name and formed == f0:
                similar = max(
                    (SequenceMatcher(None, name, s).ratio() for s in names), default=0
                )
            else:
                similar = 0
            evidence = []
            if reg and reg == reg0 and country == cc:
                evidence.append("registration")
            if tax and tax == tax0:
                evidence.append("tax")
            if same_name:
                evidence.append("name_or_alias")
            elif similar >= rules.get("near", 0.86):
                evidence.append("near_name")
            elif (
                name
                and len(name) >= rules.get("prefix", 12)
                and any(s.startswith(name) for s in names)
            ):
                evidence.append("truncated")
            elif similar >= rules.get("rename", 0.58) and city and city == c0:
                evidence.append("possible_rename")
            if post and post == p0:
                evidence.append("postal")
            if city and city == c0:
                evidence.append("city")
            if formed and formed == f0:
                evidence.append("incorporation")
            conflicts = []
            if cc != country:
                conflicts.append("jurisdiction")
            if reg and reg0 != reg:
                conflicts.append("registration")
            if tax and tax0 != tax:
                conflicts.append("tax")
            if formed and formed != f0:
                conflicts.append("incorporation")
            strength = rules.get("weights") or {
                "registration": 60,
                "tax": 60,
                "name_or_alias": 40,
                "near_name": 33,
                "possible_rename": 10,
                "truncated": 20,
                "postal": 15,
                "city": 7,
                "incorporation": 30,
            }
            score = sum(strength[x] for x in evidence)
            if not (
                set(
                    rules.get(
                        "required",
                        {
                            "registration",
                            "tax",
                            "name_or_alias",
                            "near_name",
                            "truncated",
                            "possible_rename",
                        },
                    )
                )
                & set(evidence)
            ):
                continue
            ranked.append(
                {"kyc": k, "score": score, "signals": evidence, "conflicts": conflicts}
            )
        ranked.sort(key=lambda v: (-v["score"], v["kyc"]))
        if not ranked:
            return "unmatched", None, "no_supported_candidate", []
        best = ranked[0]
        signals = set(best["signals"])
        if (rh and th and not rh & th) or best["conflicts"]:
            return "review", None, "contradictory_evidence", ranked
        if len(ranked) > 1 and best["score"] - ranked[1]["score"] < rules.get(
            "margin", 15
        ):
            return "review", None, "ambiguous", ranked
        if signals & set(rules.get("strong", ["registration", "tax"])) and best[
            "score"
        ] >= rules.get("identifier", 80):
            return "matched", best["kyc"], "corroborated_identifier", ranked
        if (
            (date.fromisoformat(as_of) if as_of else AS_OF)
            - date.fromisoformat(updated)
        ).days > rules.get("maxAge", 730):
            return "review", None, "stale_without_identifier", ranked
        if (
            "incorporation" in signals
            and signals & set(rules.get("support", ["postal", "city"]))
            and signals & set(rules.get("names", ["name_or_alias", "near_name"]))
            and best["score"] >= rules.get("name", 70)
        ):
            return "matched", best["kyc"], "corroborated_name", ranked
        return "review", None, "insufficient_support", ranked


def resolve(db):
    if not (db.folder / "manifest.json").exists():
        raise ValueError("Incomplete snapshot")
    resolver = Resolver(db.read("parties"))
    pending = db.folder / "building.sqlite"
    summary = {}
    with closing(sqlite3.connect(pending)) as index:
        index.executescript("""
            DROP TABLE IF EXISTS decisions;
            DROP TABLE IF EXISTS concerns;
            CREATE TABLE decisions (directory TEXT, local_id TEXT, status TEXT, kyc TEXT, reason TEXT,
                candidates TEXT, PRIMARY KEY(directory,local_id));
            CREATE TABLE concerns (kyc TEXT, directory TEXT, local_id TEXT);
        """)
        for table, fields in PARTIES.items():
            counts = Counter()
            for row in db.read(table):
                status, k, reason, ranked = resolver.match(table, row)
                ident = row[fields[0]]
                counts[status] += 1
                index.execute(
                    "INSERT INTO decisions VALUES (?,?,?,?,?,?)",
                    (
                        table,
                        ident,
                        status,
                        k,
                        reason,
                        json.dumps(ranked, separators=(",", ":")),
                    ),
                )
                if status == "review":
                    index.executemany(
                        "INSERT INTO concerns VALUES (?,?,?)",
                        [(v["kyc"], table, ident) for v in ranked],
                    )
            index.commit()
            summary[table] = dict(counts)
            print(table, dict(counts), flush=True)
        index.executescript(
            "CREATE INDEX by_party ON decisions(kyc); CREATE INDEX impacted ON concerns(kyc);"
        )
        metadata = json.loads((db.folder / "manifest.json").read_text())
        if metadata.get("profile") == "phase11-v1":
            from .review11 import apply_history

            changes = apply_history(db, index, resolver, metadata["identity_history"])
            print("Verified history promotions", changes, flush=True)
            for t in PARTIES:
                summary[t] = dict(
                    index.execute(
                        "SELECT status,count(*) FROM decisions WHERE directory=? GROUP BY status",
                        (t,),
                    )
                )
        index.commit()
    pending.replace(db.folder / "resolution.sqlite")
    return summary


def open_index(db):
    return sqlite3.connect(
        (db.folder / "resolution.sqlite").resolve().as_uri() + "?mode=ro", uri=True
    )
