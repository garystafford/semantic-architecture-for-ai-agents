"""ER6–ER8. Resolve only open candidates using observed fields and dated evidence."""

import json
from collections import Counter, defaultdict
from math import log

from ..enterprise.report import DAY
from ..enterprise.resolve import canonical, clean
from ..enterprise.schema import PARTIES


def history_valid(record, p, observed):
    country, old, tax, former, start, transition, current, name, event, end, revoked = (
        record
    )
    if not (
        p["incorporated"] <= start <= observed <= DAY <= end
        and start < transition <= DAY
    ):
        return False
    if revoked and revoked <= DAY or event not in {"renewal", "rename", "renumber"}:
        return False
    if not old or (old != current) != (event == "renumber"):
        return False
    if (country, current, tax, name) != (
        p["jurisdiction"],
        p["registration"],
        p["tax_id"],
        p["legal_name"],
    ):
        return False
    return former == name or (event == "rename" and former in p["aliases"])


def signature(cc, name, formed, city):
    return cc, canonical(name), formed, clean(city)


def load_records(path, people):
    signatures = {}
    for k, p in people.items():
        sig = signature(
            p["jurisdiction"], p["legal_name"], p["incorporated"], p["address"]["city"]
        )
        signatures[sig] = k if sig not in signatures else None
    filings = Counter()
    archive = {}
    with path.open() as f:
        for kind, *parts in map(json.loads, f):
            if kind == "filing":
                cc, r, tax, name, formed, city, start, end = parts
                k = signatures.get(signature(cc, name, formed, city))
                if k and start <= DAY <= end:
                    p = people[k]
                    filings[k] += (
                        1 if (r, tax) == (p["registration"], p["tax_id"]) else 2
                    )
            elif kind == "archive":
                t, i, *data = parts
                archive[t, i] = data if (t, i) not in archive else None
            else:
                raise ValueError("Unknown record")
    return {k for k, n in filings.items() if n == 1}, archive


def context(db, people, reviews, anchors):
    # Keep original fields for reviewed rows. Trust only ER0's observed identifiers.
    observed = {}
    support = defaultdict(lambda: defaultdict(dict))
    unique = Counter()
    for p in people.values():
        unique["registration", p["jurisdiction"], clean(p["registration"])] += 1
        unique["tax", "", clean(p["tax_id"])] += 1
    for t, fields in PARTIES.items():
        for row in db.read(t):
            i, name, cc, r, tax, _, _, _, day = [row[f] for f in fields]
            x = t, i
            if x in reviews:
                observed[x] = (day, canonical(name))
            if x not in anchors or day > DAY:
                continue
            k = anchors[x]
            p = people[k]
            if p["jurisdiction"] != cc:
                continue
            for f, c, v, col in [
                ("registration", cc, r, "registration"),
                ("tax", "", tax, "tax_id"),
            ]:
                value = clean(v)
                if value and unique[f, c, value] == 1 and value == clean(p[col]):
                    d = support[k][t]
                    d[f] = min(i, d.get(f, i))
    return observed, support, unique


def conflict_case(best, ranked, person, unique):
    signals = set(best["signals"])
    if (
        len(best["conflicts"]) != 1
        or not {"name_or_alias", "incorporation", "city"} <= signals
    ):
        return None
    bad = best["conflicts"][0]
    if bad == "registration":
        good = "tax"
        key = good, "", clean(person["tax_id"])
    elif bad == "tax":
        good = "registration"
        key = good, person["jurisdiction"], clean(person["registration"])
    else:
        return None
    if good not in signals or unique[key] != 1:
        return None
    for other in ranked[1:]:
        alt = set(other["signals"])
        if (
            good in alt
            or "incorporation" in alt
            or ({"name_or_alias", "near_name"} & alt and "city" in alt)
        ):
            return None
    return good, bad, any(bad in c["signals"] for c in ranked[1:])


def score_sources(x, case, support, weights):
    """One vote per other directory. At least one must supply the disputed field."""
    good, bad, _ = case or (None, None, False)
    value = log(weights[x[0]][good]["odds"]) if good else 0
    evidence = []
    corrected = False
    for t, fields in sorted(support.items()):
        if t == x[0] or not fields:
            continue
        f = (
            bad
            if bad in fields
            else max(sorted(fields), key=lambda a: weights[t][a]["odds"])
        )
        corrected |= f == bad
        value += log(weights[t][f]["odds"])
        evidence.append([t, fields[f], f])
    if (corrected if case else len(evidence) >= 2) and value >= log(100):
        return {"log_odds": round(value, 5), "anchors": evidence}
    return None


class Resolver:
    def __init__(
        self, people, ctx, weights, anchors, neighbors, proofs, filings, archives
    ):
        self.people = people
        self.observed, self.support, self.unique = ctx
        self.weights = weights
        self.anchors = anchors
        self.neighbors = neighbors
        self.proofs = proofs
        self.filings = filings
        self.archives = archives

    def decide(self, stage, x, reason, ranked):
        if not ranked or reason == "ambiguous":
            return
        best = ranked[0]
        k = best["kyc"]
        p = self.people[k]
        day, name = self.observed[x]
        if not p["incorporated"] <= day <= DAY:
            return
        signals = set(best["signals"])
        proofs = self.proofs.get(x, {})
        if any(v != k for v in proofs.values()):
            return
        case = conflict_case(best, ranked, p, self.unique)
        disputed = reason == "contradictory_evidence" or best["conflicts"]
        if disputed and not case:
            return
        if (
            not case
            and len(ranked) > 1
            and any(
                "incorporation" in c["signals"] or "city" in c["signals"]
                for c in ranked[1:]
            )
        ):
            return
        if not (
            {"name_or_alias", "near_name", "possible_rename", "truncated"} & signals
            and "city" in signals
        ):
            return
        filed = k in self.filings and name == canonical(p["legal_name"])
        if stage == 6:
            if case and ("certificate" in proofs or (filed and not case[2])):
                return k, {
                    "rule": "certificate" if "certificate" in proofs else "filing",
                    "corrected": case[1],
                }
            return
        if x in self.archives:
            entry = self.archives[x]
            if not entry or not history_valid(entry, p, day):
                return
        if stage == 7:
            if "onboarding" in proofs:
                return k, {"rule": "prior_verification", "observed": day}
            if x in self.archives:
                return k, {"rule": "archive", "event": entry[8], "observed": day}
            if (
                not case
                and reason == "stale_without_identifier"
                and {"incorporation", "name_or_alias"} <= signals
                and day < p["kyc_review"] <= DAY
            ):
                return k, {
                    "rule": "kyc_refresh",
                    "observed": day,
                    "reviewed": p["kyc_review"],
                }
            return
        if stage != 8 or (case and case[2] and not filed):
            return
        score = score_sources(x, case, self.support.get(k, {}), self.weights)
        if not score:
            return
        if case:
            return k, {
                "rule": "filing_and_sources" if case[2] else "sources",
                "corrected": case[1],
                **score,
            }
        peers = self.neighbors.get(x, set())
        contract = peers and {self.anchors.get(y) for y in peers} == {k}
        if "incorporation" in signals or (contract and "name_or_alias" in signals):
            return k, {
                "rule": (
                    "sources" if "incorporation" in signals else "servicing_and_sources"
                ),
                **score,
            }
