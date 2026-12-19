"""Train additive log likelihood ratios on separate generated positive and negative pairs."""

from collections import Counter
from math import exp, log
from random import Random

from ..enterprise.resolve import Resolver, canonical, clean
from ..enterprise.schema import PARTIES
from ..enterprise.synthetic import group


def features(signals):
    s = set(signals)
    name = next(
        (
            x
            for x in ("name_or_alias", "near_name", "possible_rename", "truncated")
            if x in s
        ),
        "different",
    )
    return [name, "incorporation" in s, "city" in s, "postal" in s]


def fit():
    data = [group(i, 271828) for i in range(2, 4002)]
    resolver = Resolver(p for batch, _, _ in data for p in batch["parties"])
    by_country = {}
    for k, row in resolver.master.items():
        by_country.setdefault(row[0], []).append(k)
    counts = [Counter(), Counter()]
    rng = Random(565)

    def add(y, signals):
        counts[y]["n"] += 1
        counts[y].update(enumerate(features(signals)))

    for batch, truth, _ in data:
        actual = {(t, i): k for t, i, k, _ in truth}
        for table, fields in PARTIES.items():
            for row in batch[table]:
                ident, name, cc, _, _, post, formed, city, _ = [row[f] for f in fields]
                target = actual[table, ident]
                for v in resolver.match(table, row)[3]:
                    add(int(v["kyc"] == target), v["signals"])
                # Include nonmatches from within the same jurisdiction as well as
                # all competing candidates returned by the production blocker.
                other = rng.choice(by_country[cc])
                if other == target:
                    continue
                _, names, _, _, p, f, c = resolver.master[other]
                flags = {
                    "name_or_alias": canonical(name) in names,
                    "postal": post and clean(post) == p,
                    "incorporation": formed == f,
                    "city": clean(city) == c,
                }
                add(0, [k for k, v in flags.items() if v])
    weights = []
    for j, levels in enumerate(
        [
            ["name_or_alias", "near_name", "possible_rename", "truncated", "different"],
            [True, False],
            [True, False],
            [True, False],
        ]
    ):

        def prob(y, x, j=j, levels=levels):
            return (counts[y][j, x] + 1) / (counts[y]["n"] + len(levels))

        weights.append({str(x): log(prob(1, x) / prob(0, x)) for x in levels})
    # Sparse negative pairs must not make a misspelling stronger than an exact name.
    for feature in ("near_name", "truncated", "possible_rename"):
        weights[0][feature] = min(weights[0][feature], weights[0]["name_or_alias"])
    return {
        "weights": weights,
        "positive_pairs": counts[1]["n"],
        "negative_pairs": counts[0]["n"],
        "minimum_ratio": 10000,
    }


def likelihood(model, signals):
    return exp(
        sum(w[str(x)] for w, x in zip(model["weights"], features(signals), strict=True))
    )
