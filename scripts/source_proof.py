"""Independent release controls using native observed contracts. No semantic engine imports."""

from collections import Counter, defaultdict
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from harbor.contract import GRADES, MONTHS, canonical, require
from harbor.native import root


def exact(a, r):
    return int(
        (Decimal(a) * Decimal(r) / 1000000).quantize(Decimal(1), rounding=ROUND_HALF_UP)
    )


def inside(r, d):
    return r["valid_from"] <= d <= r["valid_until"] and r["recorded"][:10] <= d


def live(r, d):
    return r["start"] <= d <= (r["early"] or r["end"]) and r["state"] != "cancelled"


def observed_close(rows, key, value):
    selected = {}
    for row in rows:
        if row["recorded"][:10] > row["valued"]:
            continue
        identity = (row[key], row["valued"])
        previous = selected.get(identity)
        require(
            not previous or previous["recorded"] != row["recorded"] or previous == row,
            "conflicting closing evidence",
        )
        if previous is None or previous["recorded"] < row["recorded"]:
            selected[identity] = row
    return {k: r[value] for k, r in selected.items()}


class Proof:
    def __init__(self, name, meta):
        self.name = name
        self.meta = meta
        self.count = Counter()
        self.grades = defaultdict(set)
        self.pairs = defaultdict(set)
        self.book = Counter()
        self.incomplete = set()
        self.witnesses = []
        self.distributions = defaultdict(Counter)

    def observe(self, d):
        # Work solely from source registration, never a hidden match/answer key.
        if d["fx"]:
            self.rates = observed_close(
                [
                    x
                    for x in d["fx"]
                    if x["quote"] == "USD" and x["rate_type"] == "close"
                ],
                "currency",
                "rate",
            )
        day = "2025-12-31"
        valid = {r["registration"]: r["party"] for r in d["parties"] if inside(r, day)}
        regs = {r["party"]: r["jurisdiction"] for r in d["parties"] if inside(r, day)}
        regkeys = {
            "subjects": ("subject_id", "registration"),
            "customers": ("cif", "company_no"),
            "borrowers": ("borrower_id", "registry_no"),
            "counterparties": ("cp_id", "incorp_ref"),
        }
        mapping = {}
        possible = defaultdict(set)
        for t, (i, ref) in regkeys.items():
            mapping[t] = {}
            for row in d[t]:
                if inside(row, day):
                    mapping[t][row[i]] = valid.get(row[ref])
                    if not row[ref]:
                        possible[t].update(
                            valid.get(r) for r in row["bounds"].split(",")
                        )
        incoming = defaultdict(set)
        for e in d["edges"]:
            if inside(e, day) and e["right"] == "control" and not e["disputed"]:
                incoming[e["investee"]].add(e["holder"])

        def roots(p, seen=frozenset()):
            if p in seen:
                return {None}
            if not incoming[p]:
                return {p}
            return set().union(*(roots(q, seen | {p}) for q in incoming[p]))

        root_for = {}
        for p in regs:
            candidates = roots(p)
            root_for[p] = next(iter(candidates)) if len(candidates) == 1 else None
        self.count["roots"] += sum(k == v for k, v in root_for.items())
        self.count["companies"] += len(regs)
        self.count["parties_with_two_control_paths"] += sum(
            len(v) > 1 for v in incoming.values()
        )
        self.count["new_customers"] += sum(r["valid_from"] > day for r in d["parties"])
        self.distributions["group_size"].update(Counter(root_for.values()).values())
        activities = defaultdict(list)
        for x in d["filings"]:
            if (
                x["role"] == "activity"
                and x["designation"] == "primary"
                and x["approved"]
                and inside(x, day)
            ):
                activities[x["party"]].append(x["code"])
        reviews = defaultdict(list)
        for x in d["ratings"]:
            if max(x["effective"], x["recorded"][:10]) <= day:
                reviews[mapping["subjects"].get(x["subject_id"])].append(x)
        accounts = defaultdict(list)
        movements = Counter()
        for r in d["accounts"]:
            accounts[r["bridge"]].append(r)
        self.distributions["accounts_per_bridge"].update(
            len(v) for v in accounts.values()
        )
        for e in d["postings"]:
            self.count["entries_at_close"] += e["booked"][:10] <= day
            if e["booked"][:7] == "2025-12":
                movements[e["account"]] += e["delta"]
            if e["reversal"]:
                self.count["reversals"] += 1
        self.count["december_declines"] += sum(v < 0 for v in movements.values())
        self.count["zero_net"] += sum(v == 0 for v in movements.values())
        self.count["terminal_controls"] += sum(
            r["closed"] <= MONTHS[-1] for r in d["accounts"]
        )
        fields = {v["facility"]: v for v in d["lines"] if inside(v, day)}
        security = defaultdict(set)
        pledge = {}
        for s in d["security"]:
            if s["facility"] in fields and inside(s, day):
                security[s["pledge"]].add(s["facility"])
                pledge[s["facility"]] = s["pledge"]
        totals = Counter()
        movers = Counter()
        maturing = Counter()
        shared = Counter()
        qual = defaultdict(list)
        pending = set()
        for r in fields.values():
            owner = mapping["borrowers"][r["borrower_id"]]
            legs = accounts[r["bridge"]]
            feasible = owner and all(
                mapping["customers"][x["cif"]] == owner for x in legs
            )
            if not feasible:
                self.count["incomplete_servicing"] += int(bool(owner))
                pending.add(root_for.get(owner))
                continue
            rootid = root_for[owner]
            ccy = r["currency"]
            if rootid:
                totals[rootid] += r["committed"]
            delta = sum(movements[x["account"]] for x in legs)
            movers[owner, ccy] += delta
            if day < r["maturity"] <= "2026-03-31":
                secured = len(security[pledge[r["facility"]]]) > 1
                qual[owner, ccy].append((len(legs), secured))
                maturing[owner, ccy] += delta
                if secured:
                    shared[owner, ccy] += delta
        grouped = Counter()
        for (k, c), v in movers.items():
            grouped[root_for[k], c] += v
        hits = set()
        hits_shared = set()
        parents = set()
        for pair, v in movers.items():
            k, c = pair
            p = root_for[k]
            if k == p or regs.get(p) != "DE" or v >= 0:
                continue
            if not qual[pair]:
                self.count["wrong_currency_only"] += any(
                    qual[k, cc]
                    for cc in [
                        cc for person, cc in list(qual) if person == k and cc != c
                    ]
                )
                continue
            hits.add(k)
            parents.add(p)
            self.count["movement_pairs"] += 1
            self.count["nonmaturing_legs_matter"] += v != maturing[pair]
            self.count["group_movement_differs"] += v != grouped[p, c]
            self.count["qualifying_multileg"] += any(n > 1 for n, s in qual[pair])
            if any(s for n, s in qual[pair]):
                hits_shared.add(k)
                self.count["nonshared_legs_matter"] += v != shared[pair]
            if len(self.witnesses) < 10:
                self.witnesses.append((k, c, v, grouped[p, c], k in hits_shared))
        self.count["movement_customers"] += len(hits)
        self.count["movement_roots"] += len(parents)
        self.count["shared_customers"] += len(hits_shared)
        for directory in ("borrowers", "customers", "counterparties"):
            pending.update(root_for.get(k) for k in possible[directory])
        for p in totals:
            if (
                p in possible["subjects"]
                or p in pending
                or len(activities[p]) != 1
                or not reviews[p]
            ):
                continue
            r = max(reviews[p], key=lambda r: r["effective"])
            if (
                r["state"] != "active"
                or (date.fromisoformat(day) - date.fromisoformat(r["effective"])).days
                > 365
            ):
                continue
            grade = r["grade"]
            cc = regs[p]
            act = activities[p][0]
            self.pairs[cc, act].add(grade in ["A", "BBB", "BBB+"])
            self.grades[cc].add(grade)
            self.grades[act].add(grade)
        bybranch = defaultdict(list)
        for a in d["branches"]:
            bybranch[a["account"]].append(a)
        weights = defaultdict(list)
        for r in d["weights"]:
            weights[r["facility"]].append(r)
        for r in d["lines"]:
            for v in {w["valid_from"] for w in weights[r["facility"]]}:
                legs = accounts[r["bridge"]]
                expected = {
                    b["branch"]
                    for leg in legs
                    for b in bybranch[leg["account"]]
                    if inside(b, v)
                }
                actual = [w for w in weights[r["facility"]] if inside(w, v)]
                require(
                    {w["branch"] for w in actual} == expected
                    and len(actual) == len(expected)
                    and sum(w["weight_bp"] for w in actual) == 10000,
                    "allocation scope",
                )
        self.guarantees = {r["guarantee"]: r["face"] for r in d["sureties"]}
        marks = observed_close(d["marks"], "trade", "amount")
        for close in MONTHS:

            def converted(amount, currency, close=close):
                rate = self.rates.get((currency, close))
                if not rate:
                    self.incomplete.add(close)
                    self.count["missing_rates"] += 1
                    return 0
                return exact(amount, rate)

            for r in d["lines"]:
                if inside(r, close):
                    self.book[close] += converted(r["committed"], r["currency"])
            for r in d["guarantee_register"]:
                if live(r, close):
                    self.book[close] += converted(
                        self.guarantees[r["instrument"]],
                        r["currency"],
                    )
            for r in d["trade_register"]:
                if live(r, close):
                    if (r["instrument"], close) not in marks:
                        self.count["missing_marks"] += 1
                        self.incomplete.add(close)
                    else:
                        self.book[close] += converted(
                            marks[r["instrument"], close],
                            r["currency"],
                        )

    def result(self):
        detail = {
            "native": dict(self.count),
            "known_book_usd": dict(self.book),
            "book_usd": {
                d: None if d in self.incomplete else self.book[d] for d in MONTHS
            },
            "complete_country_activity_pairs": sum(
                len(x) == 2 for x in self.pairs.values()
            ),
            "dimensions_with_six_grades": sum(
                set(GRADES) <= x for x in self.grades.values()
            ),
            "distributions": {k: dict(v) for k, v in self.distributions.items()},
        }
        output = root() / "private" / self.name
        (output / "reconciliation.json").write_text(canonical(detail))
        (output / "movement-checks.json").write_text(canonical(self.witnesses))
        if self.meta["domain"] == "corporate" and self.meta["groups"] >= 25000:
            require(
                self.count["companies"] >= 100000
                and self.count["entries_at_close"] >= 8000000,
                "scale control",
            )
            require(
                detail["complete_country_activity_pairs"] >= 221
                and detail["dimensions_with_six_grades"] >= 30,
                "peer coverage",
            )
            require(
                0 < self.count["shared_customers"] < self.count["movement_customers"]
                and self.count["movement_roots"] >= 2
                and all(
                    self.count[x] > 0
                    for x in [
                        "group_movement_differs",
                        "qualifying_multileg",
                        "nonmaturing_legs_matter",
                        "wrong_currency_only",
                        "nonshared_legs_matter",
                    ]
                ),
                "joint temporal coverage",
            )
        return detail
