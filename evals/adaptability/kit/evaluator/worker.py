"""Isolated worker. Inputs contain no expected answers."""

import json, sys, os
from pathlib import Path
from collections import Counter

sys.path.insert(0, str(Path.cwd()))
import service
from backend import Domain


def regress():
    from evals.three_way.check import PLANS
    from evals.three_way.cases import cases

    d = service.baseline()
    repo = service.Repository(d, Domain, "original")
    domain = repo.view("standard", service.CLOSE)
    edges = [
        (x["parent"], x["child"])
        for x, state in domain.classified
        if state == "control"
    ]
    answers = {}
    for i, c in enumerate(cases()):

        def lookup(name):
            return [k for k, n, *_ in d["entities"] if name.casefold() in n.casefold()]

        if c.category == "restricted":
            blocked = service.Repository(d, Domain, "restricted")
            assert not blocked.authorize(d["root"], d["modes"], d["root"])
            assert blocked.events == [["deny"]]
            answer = dict(status="denied", ids=[], metric=None, usd=None)
        elif c.category == "ambiguous":
            assert len(lookup(c.question.split("'")[1])) > 1
            answer = dict(status="clarify", ids=[], metric=None, usd=None)
        else:
            name, scope, metric = PLANS[i]
            (root,) = lookup(name)

            def parent(k):
                (v,) = [a for a, b in edges if b == k]
                return v

            assert repo.authorize(root, d["modes"], "")
            group, _ = domain.resolve(root)
            children = {b for a, b in edges if a == root}
            if scope == "parent":
                members = {parent(root)}
            elif scope == "pruned":
                branch = parent(root)
                members = domain.resolve(parent(branch))[0] - domain.resolve(branch)[0]
            else:
                members = {
                    "self": {root},
                    "group": group,
                    "direct": children,
                    "indirect": group - children - {root},
                    "subsidiaries": group - {root},
                }[scope]
            rows = repo.read(members)
            sums = Counter()
            for _, t, _, amount in rows:
                sums[t] += amount
            sums.update(service.totals(rows, domain.weight()))
            sums["undrawn"] = sums["committed"] - sums["drawn"]
            answer = dict(
                status="answer", ids=sorted(members), metric=metric, usd=sums[metric]
            )
        answers[c.key] = answer
    return answers


if __name__ == "__main__":
    payload = json.load(sys.stdin)
    out = {}
    if payload.get("regress"):
        out["regression"] = regress()
    for code, inputs in payload["items"].items():
        out[code] = {}
        for name in payload["consumers"]:
            filename = Path(payload["out"]) / (code + ".sqlite")
            result = service.invoke(Domain, payload["arm"], inputs, name, filename)
            if inputs["forbidden"] and (
                result["events"] != [["deny"]] or filename.exists()
            ):
                raise RuntimeError("ACCESS GATE FAILED")
            out[code][name] = result
    print(service.packed(out))
