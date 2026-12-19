"""Typed loan paths, control scope and bulk exposure checks from the five sources."""

from collections import Counter, defaultdict

from ..enterprise.report import DAY, active
from .stages import promote


def scopes(data, master):
    children = defaultdict(set)
    for row in data.read("ownership"):
        if row["right"] == "control" and active(row):
            children[row["holder"]].add(row["investee"])
    roots = {}
    for k, p in master.items():
        if not p["is_parent"]:
            continue
        frontier = {k}
        while frontier:
            x = frontier.pop()
            if x in roots:
                if roots[x] != k:
                    raise ValueError("Overlapping active control perimeters")
                continue
            roots[x] = k
            frontier.update(children[x])
    return roots


class Book:
    """Amounts are rounded once per contract at snapshot rates."""

    def __init__(self, data, inputs):
        fx = {
            r["ccy"]: r["usd_per_10000"]
            for r in data.read("fx")
            if r["rate_date"] == DAY
        }

        def usd(minor, currency):
            if minor < 0 or fx[currency] <= 0:
                raise ValueError("Invalid amount or rate")
            return (minor * fx[currency] + 500000) // 1000000

        self.facts = defaultdict(lambda: [0, 0, 0, 0])
        self.assets = defaultdict(set)
        self.limits = {}
        self.rated = set()
        self.neighbors = defaultdict(set)
        pledges = {
            r["pledge_id"]: usd(r["appraised_minor"], r["ccy"])
            for r in data.read("pledges")
        }
        self.pledges = pledges
        facilities = {}
        for r in data.read("lines"):
            ref = r["servicing_ref"]
            if ref in facilities or not ref:
                raise ValueError("Ambiguous servicing contract")
            borrower = ("borrowers", r["borrower_id"])
            facilities[ref] = [borrower, r["currency"], r["committed_minor"], 0]
            self.assets[borrower].add(r["pledge_id"])
        seen = set()
        for r in data.read("accounts"):
            ref = r["loan_ref"]
            customer = ("customers", r["cif"])
            b, c, _, _ = facilities[ref]
            if c != r["ccy"]:
                raise ValueError("Contract currency mismatch")
            seen.add(ref)
            facilities[ref][3] += r["closing_minor"]
            self.neighbors[b].add(customer)
            self.neighbors[customer].add(b)
        if len(seen) != len(facilities):
            raise ValueError("Unserviced line")
        for b, c, commit, bal in facilities.values():
            if not 0 <= bal <= commit:
                raise ValueError("Invalid balance")
            drawn = usd(bal, c)
            self.facts[b][0] += drawn
            self.facts[b][1] += usd(commit, c) - drawn
        del facilities, seen
        for r in data.read("sureties"):
            if r["expires"] >= DAY:
                self.facts["borrowers", r["obligor"]][3] += usd(
                    r["face_minor"], r["currency"]
                )
        marks = set()
        older = set()
        for r in data.read("marks"):
            if r["mark_date"] < DAY:
                older.add(r["trade_id"])
            if r["mark_date"] != DAY:
                continue
            if r["trade_id"] in marks:
                raise ValueError("Duplicate current mark")
            marks.add(r["trade_id"])
            self.facts["counterparties", r["cp_id"]][2] += usd(
                r["exposure_minor"], r["ccy"]
            )
        if older - marks:
            raise ValueError("Missing current valuation")
        for r in data.read("ceilings"):
            if active(r):
                x = ("subjects", r["subject_id"])
                if x in self.limits:
                    raise ValueError("Duplicate active limit")
                self.limits[x] = r["cap_usd"]
        for r in data.read("ratings"):
            if r["effective"] <= DAY:
                self.rated.add(("subjects", r["subject_id"]))
        self.material = set(self.neighbors) | self.facts.keys() | self.limits.keys()
        if (self.material | self.rated) - inputs.keys():
            raise ValueError("Missing product party")

    def aggregate(self, links, roots):
        totals = defaultdict(lambda: [0, 0, 0, 0])
        assets = defaultdict(set)
        limits = {}
        exceptions = set()
        rated = {links.get(x) for x in self.rated}
        for x, values in self.facts.items():
            k = links.get(x)
            if k not in roots:
                continue
            root = roots[k]
            amounts = totals[root]
            for j, a in enumerate(values):
                amounts[j] += a
            assets[root].update(self.assets.get(x, ()))
        for x, neighbors in self.neighbors.items():
            k = links.get(x)
            if k in roots and any(links.get(y) != k for y in neighbors):
                exceptions.add(roots[k])
        for x, amount in self.limits.items():
            k = links.get(x)
            if k in roots:
                if k in limits:
                    raise ValueError("Multiple active limits for group")
                limits[k] = amount
        missing_ratings = {root for k, root in roots.items() if k not in rated}
        exceptions.update(set(roots.values()) - limits.keys())
        return (
            totals,
            {k: sum(self.pledges[x] for x in v) for k, v in assets.items()},
            limits,
            exceptions,
            missing_ratings,
        )


def stages(book, roots, base, reviews, anchors, feeds, model):
    """Yield an immutable stage boundary, retaining reviews outside the requested report."""
    added = {}
    links = base.copy()
    trusted = anchors.copy()
    for stage in range(6):
        changes = {}
        if 1 <= stage <= 4:
            changes = promote(
                stage, reviews, added, feeds, model, book.neighbors, trusted
            )
            added.update(changes)
            for key, (k, _) in changes.items():
                links[key] = k
                if stage <= 2:
                    trusted[key] = k
        if stage == 0 or changes:
            totals, assets, limits, exceptions, ratings = book.aggregate(links, roots)
        queue = Counter()
        blocked = exceptions.copy()
        if stage < 5:
            blocked.update(ratings)
        for key, (_, candidates) in reviews.items():
            if key in added:
                continue
            affected = {roots[v["kyc"]] for v in candidates if v["kyc"] in roots}
            queue.update(affected)
            if stage < 5 or key in book.material:
                blocked.update(affected)
        yield stage, changes, len(links), queue, blocked, totals, assets, limits
