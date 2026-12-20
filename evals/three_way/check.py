"""Reference plans for tool qualification only. Never sent to the agent."""

from .cases import ARMS, cases
from .snapshot import require
from .study import grade
from .tools import Session

# Exact name, manual scope and metric for each monetary case. Independent of answer IDs.
PLANS = [
    ("Meridian Global Holdings", "self", "drawn"),
    ("Firpoint Capital Holdings", "self", "undrawn"),
    ("Wildford Marine Holdings", "self", "derivatives"),
    ("Highridge Pharma Logistics", "self", "guarantees"),
    ("Redline Materials Holdings", "self", "limit"),
    ("Brookvale Supply", "self", "usage"),
    ("Meridian Global Holdings", "group", "drawn"),
    ("Newland Textiles Holdings", "group", "derivatives"),
    ("Summitbend Software Holdings", "group", "undrawn"),
    ("Lakebell Marine Holdings", "group", "usage"),
    ("Birchhurst Transport Holdings", "group", "drawn"),
    ("Ridgegate Capital Holdings", "group", "guarantees"),
    ("Meridian Global Holdings", "indirect", "usage"),
    ("Newland Textiles Holdings", "direct", "drawn"),
    ("Goldhollow Pharma Distribution", "parent", "guarantees"),
    ("Lakespring Mining Holdings", "indirect", "undrawn"),
    ("Bluebrook Chemical Exports", "pruned", "usage"),
    ("Bluerock Manufacturing", "group", "drawn"),
    ("Meridian Global Holdings", "group", "excess"),
    ("Redstone Chemical Holdings", "group", "usage"),
    ("Tidegrove Transport Holdings", "group", "excess"),
    ("Stonebrook Aerospace Holdings", "group", "usage"),
    ("Rockbrook Textiles Holdings", "group", "excess"),
    ("Baybay Marine Holdings", "group", "excess"),
]


def plan(index, case, arm, call):
    if case.category == "restricted":
        require(
            call("find", name="Holdings") == {"error": "access denied for this report"},
            "ACL bypass",
        )
        return dict(status="denied", ids=[], metric=None, usd=None)
    if case.category == "ambiguous":
        hits = call("find", name=case.question.split("'")[1])
        require(len(hits["matches"]) > 1, "Ambiguous case has no collision")
        return dict(status="clarify", ids=[], metric=None, usd=None)
    name, scope, metric = PLANS[index]
    directory = call("find", name=name)
    (root,) = directory["matches"]
    ids = []
    if scope in ("parent", "pruned"):

        def parent(k):
            if arm == "ontology":
                (value,) = call("relationships", root=k)["controlling_parents"]
            else:
                (value,) = [
                    p
                    for p, c, t, start, end in directory["edges"]
                    if c == k and t == "control" and not end
                ]
            return value

        branch = parent(root)
        if scope == "parent":
            root, scope = branch, "self"
        else:
            root, scope = parent(branch), "explicit"
            if arm == "ontology":
                top = call("relationships", root=root)
                lower = call("relationships", root=branch)
                ids = sorted(
                    {root, *top["direct"], *top["indirect"]}
                    - {branch, *lower["direct"], *lower["indirect"]}
                )
            else:
                ids = [root] + [
                    c
                    for p, c, t, start, end in directory["edges"]
                    if p == root and t == "control" and not end and c != branch
                ]
    if arm == "sql":
        condition = {
            "explicit": ">=0 AND b.id IN (" + ",".join(repr(i) for i in ids) + ")",
            "self": "=0",
            "group": ">=0",
            "subsidiaries": ">0",
            "direct": "=1",
            "indirect": ">1",
        }[scope]
        expr = {
            "drawn": "drawn",
            "undrawn": "committed-drawn",
            "derivatives": "derivatives",
            "guarantees": "guarantees",
            "limit": "cap",
            "usage": "committed+derivatives+guarantees",
            "excess": "committed+derivatives+guarantees-cap",
        }[metric]
        sql = f"SELECT b.id,{expr} AS amount FROM balances b JOIN membership m ON b.id=m.id WHERE m.root='{root}' AND depth{condition}"
        rows = call("query", sql=sql)["rows"]
        return dict(
            status="answer",
            ids=sorted(r["id"] for r in rows),
            usd=max(0, sum(r["amount"] for r in rows)),
            metric=metric,
        )
    if arm == "ontology" and scope not in ("self", "explicit"):
        graph = call("relationships", root=root)
        members = graph["direct"] + graph["indirect"]
        if metric != "excess":
            ids = {
                "group": [root] + members,
                "subsidiaries": members,
                "direct": graph["direct"],
                "indirect": graph["indirect"],
            }[scope]
            scope = "explicit"
    result = call("measure", root=root, scope=scope, ids=ids, metric=metric)
    if arm == "ontology" and metric == "excess":
        require(
            sorted([root] + members) == result["ids"],
            "Graph disagrees with metric scope",
        )
    return dict(status="answer", **result)


def qualify(data):
    checks = 0
    for arm in ARMS:
        for index, case in enumerate(cases()):
            session = Session(arm, data, case.principal)
            calls = []

            def call(tool, **args):
                result = session.run(tool, args)
                calls.append(dict(name=tool, arguments=args, result=result))
                return result

            try:
                answer = plan(index, case, arm, call)
                score = grade(case, answer, calls, session.audit)
                require(
                    score["passed"], f"{arm} {case.key}: {answer} vs {case.expected}"
                )
                checks += 1
            finally:
                session.close()
    return dict(offline_reference_checks=checks, model_calls=0)
