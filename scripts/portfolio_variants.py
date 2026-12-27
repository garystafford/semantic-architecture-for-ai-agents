"""Source-side boundary conditions for the corporate regression. No expected answers here."""

import json
import os
import sys
from collections import defaultdict
from functools import lru_cache

from harbor.contract import FIELDS, digest
from harbor.native import fingerprint, partition, root
from scripts.credit_bank import rates
from scripts.scenario_cases import D, observations
from scripts.load_sources import main as load
from scripts.publish_graph import publish, verify
from scripts.portfolio_controls import BUNDLE, SEED, book


@lru_cache(None)
def anchors():
    data, values = book()
    companies = {r[0]: r for d in data for r in d["parties"]}
    return [(companies[k], v[1]) for k, v in sorted(values.items()) if v[1] > 0]


def anchor(key):
    a = anchors()
    return a[int(digest(key)[:8], 16) % len(a)]


def factor(key):
    # Preserve the odd-dollar residual in allocation and the halfway rounding tests.
    _, gross = anchor(key)
    if key.startswith("R"):
        return 101
    if key.startswith("F8."):
        return 1 + 10 * (gross // 1150)
    if key.startswith("F6."):
        return 1 + 2 * (gross // 20000)
    return 1 + 2 * (gross // 2000)


def packet(key, *, directory_name=None):
    family, variant = key.split(".")
    d = observations(family, variant)
    parent, _ = anchor(key)
    multiplier = factor(key)
    retail = family.startswith("R")
    for table, rows in d.items():
        for r in rows:
            if not retail:
                for field in ("party", "holder", "investee"):
                    if r.get(field) == "P":
                        r[field] = parent[0]
                for field in (
                    "legal_name",
                    "display_name",
                    "obligor_name",
                    "rated_name",
                    "short_name",
                ):
                    if r.get(field) == "Aurora P":
                        r[field] = directory_name or parent[1]
                for field in (
                    "registration",
                    "company_no",
                    "registry_no",
                    "incorp_ref",
                ):
                    if r.get(field) == "RP":
                        r[field] = parent[4]
                if r.get("bounds"):
                    r["bounds"] = ",".join(
                        parent[4] if v == "RP" else v for v in r["bounds"].split(",")
                    )
            elif table == "roles" and r["company"] == "external:firm":
                r["company"] = "external:" + parent[0]
            for field in (
                "opening",
                "balance",
                "credit",
                "debit",
                "delta",
                "committed",
                "amount",
                "face",
                "cap",
            ):
                if field in r:
                    r[field] *= multiplier
            if table == "limits" and family == "F8" and r["cap"] == 113 * multiplier:
                r["cap"] = 115 * multiplier - (15 * multiplier + 5) // 10
    if family == "F6" and variant == "stale":
        fx = [r for r in rates(SEED) if not (r[2] == D and r[0] == "EUR")]
    else:
        fx = list(rates(SEED))
    d["fx"] = [dict(zip(FIELDS["fx"], r)) for r in fx]
    gaps = [("marks", "FX1", D)] if key == "F6.missing" else []
    verify(d, gaps)
    return d, gaps


def inventory():
    q = json.loads((root() / "full3/questions.json").read_text())
    return {k: v for k, v in q.items() if not k.startswith("U") and v["release"]}


def variant(k, *, published=False):
    d, gaps = packet(k)
    name = "h16b" + digest(d)[:10]
    if not published:
        return name, d, gaps

    # Historical boundary publications predate directory display-name changes.
    # Recompute the complete packet with only the old name, never alter the book.
    from scripts.credit_bank import COMPANY_NAMES, originate

    path = root() / "bundles" / "credit2_boundary" / "manifest.json"
    releases = json.loads(path.read_text())["releases"]
    if name in releases:
        return name, d, gaps
    party = anchor(k)[0]
    if party[0] in COMPANY_NAMES and "h16v5port" in releases:
        for start in (0, 125):
            original = originate(start, 125, SEED, "corporate", release="h16v5port")
            for row in original["parties"]:
                if (row[0], row[4]) == (party[0], party[4]):
                    prior, gaps = packet(k, directory_name=row[1])
                    archived = "h16b" + digest(prior)[:10]
                    if archived in releases:
                        return archived, prior, gaps
    raise ValueError(f"No published boundary packet for {k} ({name})")


def prepare(dry):
    names = {}
    for k in inventory():
        name, d, gaps = variant(k)
        if name in names:
            continue
        names[name] = k
        if dry:
            continue
        print(k, name, flush=True)

        def source(start, count, seed, domain, d=d):
            return defaultdict(
                list,
                {
                    t: [tuple(row[f] for f in FIELDS[t]) for row in rows]
                    for t, rows in d.items()
                },
            )

        def treasury(seed):
            return source(0, 1, seed, None)["fx"]

        if not (partition(name) / "inventory.json").exists():
            # Issue the absent observation to the source controller only.
            def issue(*args, gaps=gaps):
                a = source(*args)
                if gaps:
                    a["marks"].append(("FX1", D, "EUR", 0, D + "T20:00:00Z"))
                return a

            load(
                name,
                "retail" if k.startswith("R") else "corporate",
                1,
                SEED,
                issue,
                {"0": gaps},
                treasury=treasury,
            )
        meta = json.loads((partition(name) / "inventory.json").read_text())
        assert meta["parts"]["0"] == {
            t: fingerprint(rows) for t, rows in source(0, 1, SEED, None).items()
        }
    print(len(names), flush=True)
    if not dry:
        publish("credit2_boundary", list(names), root() / "bundles" / BUNDLE)


if __name__ == "__main__":
    os.umask(0o077)
    prepare("load" not in sys.argv)
