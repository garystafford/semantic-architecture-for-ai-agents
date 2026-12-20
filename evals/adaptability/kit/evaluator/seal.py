"""Create a private evaluation pack, separate from implementation workspaces."""

import csv, json, hashlib, secrets, random, sys
from pathlib import Path
from collections import defaultdict, Counter
from decimal import Decimal, ROUND_HALF_UP

HERE = Path(__file__).resolve().parents[1]
BASE = json.loads((HERE / "start/snapshot.json").read_text())
DAY = "2025-12-31"
CLOSE = DAY + "T23:59:59Z"
LATE = "2026-01-31T23:59:59Z"
NAMES = [
    "Meridian Global Holdings",
    "Meridian Logistics",
    "Meridian Components",
    "Meridian Ventures",
    "Meridian Freight Services",
    "Meridian Treasury",
    "Meridian Pacific Trading",
    "Meridian Legacy Distribution",
]
ORIG = [next(k for k, n, *_ in BASE["entities"] if n == name) for name in NAMES]


def money(rows, members, half):
    cols = Counter()
    for k, t, ref, v in rows:
        if k in members:
            cols[t] += v
    amount = cols["committed"] + cols["derivatives"] + cols["guarantees"]
    if half:
        amount -= (cols["committed"] - cols["drawn"]) // 2
    independent = sum(
        Decimal(v) * (Decimal("0.5") if half and t in ("drawn", "committed") else 1)
        for k, t, ref, v in rows
        if k in members
        and (t in ("guarantees", "derivatives", "committed") or half and t == "drawn")
    )
    assert amount == int(independent.quantize(Decimal(1), rounding=ROUND_HALF_UP))
    return dict(usage=amount, excess=max(0, amount - cols["limit"]), cap=cols["limit"])


def make(code, rng, private):
    ticket, kind = code.split("-")
    positive = kind in "PD"
    day = DAY
    data = json.loads(json.dumps(BASE))
    prefix = (
        "".join(rng.choices("ABCDEFGHJKLMNPQRSTUVWXYZ", k=5)) if private else "Meridian"
    )
    ids = {k: ("K" + secrets.token_hex(5).upper() if private else k) for k in ORIG}
    if private:
        for e in data["entities"]:
            if e[0] in ids:
                e[1] = e[1].replace("Meridian", prefix)
                e[0] = ids[e[0]]
        for row in data["facts"]:
            if row[0] in ids:
                row[0] = ids[row[0]]
                if row[1] in ("committed", "limit", "guarantees", "derivatives"):
                    row[3] += rng.randint(1, 2500) * 100
    root, log, comp, vent, freight, treasury, pacific, legacy = [ids[k] for k in ORIG]
    variable = rng.choice([comp, freight]) if private else freight
    expiration = "2025-12-30"
    observed = "2020-01-01T00:00:00Z"
    edges = []

    def add(
        a,
        b,
        t,
        start="2020-01-01",
        end="",
        ref=None,
        key=None,
        seen=observed,
        policy="",
    ):
        ref = ref or "R" + str(rng.randrange(10**9, 10**10))
        edges.append(
            dict(
                parent=a,
                child=b,
                kind=t,
                start=start,
                end=end,
                ref=ref,
                key=key or ref,
                seen=seen,
                policy=policy,
            )
        )
        return ref

    for a, b, t, start, end, ref in data.pop("edges"):
        add(ids.get(a, a), ids.get(b, b), t, start, end, ref)

    def edge(a, b):
        return next(r for r in edges if r["parent"] == a and r["child"] == b)

    ordinary = {root, log, comp, freight, treasury}
    scope = ordinary.copy()
    extras = {}
    modes = [["standard", CLOSE]]
    anchor = vent
    if ticket == "T1":
        anchor = pacific
        if kind != "N":
            edge(root, vent)["end"] = expiration if positive else day
            add(root, vent, "control", day if positive else "2026-01-01")
            if positive:
                scope.update([vent, pacific])
        else:
            edge(root, vent)["stake_bp"] = 4900
    if ticket == "T2":
        anchor = legacy if kind != "B" else pacific
        target = legacy if kind != "B" else vent
        add(
            root,
            target,
            "advisory" if kind == "N" else "management",
            start="2025-09-01",
            end=day if kind == "B" else "",
        )
        if kind != "N":
            scope.update([target] if target == legacy else [vent, pacific])
    if ticket == "T3":
        anchor = variable
        modes = [["internal", CLOSE]]
        add(root, log, "exclude", policy="separate" if kind == "N" else "internal")
        if kind != "N":
            scope = {root, treasury}
        if kind == "B":
            add(treasury, variable, "control")
            scope.add(variable)
    if ticket == "T4":
        modes = [["combined", CLOSE]]
        anchor = vent
        # party ordering on a guarantee is obligor -> external guarantor
        ref = add(variable, vent, "guarantor", end=expiration if kind == "N" else "")
        if kind != "N":
            extras[vent] = [ref]
        if kind == "B":
            extras[vent].append(add(treasury, vent, "guarantor"))
            add(vent, legacy, "guarantor")
    if ticket == "T5":
        anchor = variable
        modes = [["standard", CLOSE], ["standard", LATE]]
        add(
            log,
            variable,
            "withdrawal",
            start="2026-01-01" if kind == "N" else "2025-12-11",
            key=edge(log, variable)["key"],
            seen=LATE if kind == "B" else "2026-01-13T15:00:00Z",
        )
        if kind != "N":
            scope.remove(variable)
    if ticket == "T6":
        anchor = treasury
        if kind != "N":
            modes.append(["weighted", CLOSE])
        if kind == "B":
            # Three odd remainders make per-entity and final rounding differ.
            for k in [root, log, treasury]:
                next(f for f in data["facts"] if f[:2] == [k, "committed"])[3] += 1
    data["relations"] = edges
    data["root"] = root
    data["anchor"] = anchor
    data["modes"] = modes
    data["forbidden"] = (
        {1: pacific, 2: legacy, 3: treasury, 4: vent, 5: CLOSE, 6: treasury}[
            int(ticket[1])
        ]
        if kind == "D"
        else ""
    )
    standard = [root, log, comp, freight, treasury]
    expected = []
    # Explicit expected member lists above are cross-checked with a separate fixed-point pass.
    for policy, cut in modes:
        members = set(standard) if ticket == "T5" and cut == CLOSE else scope
        forecast = money(data["facts"], members, policy == "weighted")
        expected.append(
            dict(
                policy=policy,
                cut=cut,
                members=sorted(members),
                review=sorted(extras),
                **forecast,
            )
        )
    title = next(n for k, n, *_ in data["entities"] if k == root)
    lead = rng.choice(["For", "Please report for", "At the December 2025 close for"])
    wording = {
        "T1": "give the consolidated credit usage at close and all covered companies under standard control.",
        "T2": "report standard group usage and members after considering contractual authority.",
        "T3": "show the internal reporting perimeter and its credit usage after exclusions.",
        "T4": "show group usage, covered companies, and additional guarantors for the combined review.",
        "T5": "compare standard usage and members as originally reported and restated at January 31, 2026.",
        "T6": (
            "return ordinary usage and members only."
            if kind == "N"
            else "compare ordinary and weighted scenario usage and members. Include the change in usage."
        ),
    }
    question = f"{lead} {title}, {wording[ticket]}"
    return dict(code=code, data=data, expected=expected, question=question)


def dump(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"))


if __name__ == "__main__":
    folder = Path(sys.argv[1])
    folder.mkdir(exist_ok=False)
    matrix = list(csv.DictReader((HERE / "cases.csv").open()))
    for label, private in [("public", False), ("private", True)]:
        rng = random.SystemRandom() if private else random.Random(320)
        pack = [make(r["case_id"], rng, private) for r in matrix]
        assert len(pack) == 24 and (
            not private or len({x["question"] for x in pack}) == 24
        )
        out = folder / (label + ".json")
        out.write_text(dump(pack))
        print(label, hashlib.sha256(out.read_bytes()).hexdigest())
