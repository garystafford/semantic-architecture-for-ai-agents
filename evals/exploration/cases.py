"""Evaluator side only. Run once after the agent and data are frozen."""

import sys, json, secrets, random, itertools
from collections import defaultdict, Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "kit"))
from agent import sha, read, write, hashes, HERE, ARMS, order, Local
from engine import check_parity, Query, handle, ROUTES
from contextlib import closing

# Independent traversal of direct source assertions. No SQL, RDF, or derived links.
REL = {k: p for k, p, *_ in ROUTES}
FILTERS = {
    "grade": (["rating"], "label", "risk", "whose latest grade is {x}"),
    "outlook": (["rating"], "outlook", "risk", "with a {x} rating outlook"),
    "product": (["trade"], "label", "trading", "with at least one {x} trade"),
    "branch": (
        ["borrow", "serviced"],
        "label",
        "core",
        "with at least one account at the {x} branch",
    ),
    "collateral": (
        ["borrow", "security"],
        "label",
        "lending",
        "with at least one facility secured by an asset labelled {x}",
    ),
    "line": (
        ["borrow"],
        "label",
        "lending",
        "that borrow under at least one {x} facility",
    ),
}
TARGETS = {
    "mark": (
        ["trade"],
        "trading",
        "total current derivative exposure in USD across all their trades",
    ),
    "unused": (
        ["borrow"],
        "lending",
        "total unused amount in USD across all their facilities",
    ),
    "drawn": (
        ["borrow"],
        "lending",
        "total drawn principal in USD across all their facilities",
    ),
    "face": (["owe"], "lending", "total face amount in USD of all guarantees they owe"),
    "appraisal": (
        ["borrow", "security"],
        "lending",
        "total appraisal in USD of the distinct assets securing their facilities, counting shared collateral once",
    ),
    "accounts": (
        ["borrow", "serviced"],
        "core",
        "number of distinct servicing accounts across their facilities",
    ),
    "assets": (
        ["borrow", "security"],
        "lending",
        "number of distinct assets securing their facilities",
    ),
    "trades": (["trade"], "trading", "number of distinct trades on their books"),
    "ratings": (
        ["rating"],
        "risk",
        "number of distinct current rating records for those companies",
    ),
    "guarantees": (["owe"], "lending", "number of distinct guarantees they owe"),
}


def index(d):
    rel = defaultdict(set)
    for u, p, v, ref in d["links"]:
        rel[u, p].add(v)
    return rel


def walk(rel, ids, path):
    for p in path:
        ids = {v for u in ids for v in rel[u, p]}
    return set(ids)


def perimeter(rel, k, scope):
    if scope == "self":
        return {k}
    if scope == "direct":
        return rel[k, "direct"]
    group = {k}
    while children := walk(rel, group, ["direct"]) - group:
        group.update(children)
    return group if scope == "group" else group - {k}


def qualify(d, rel, p):
    members = perimeter(rel, p["root"], p["scope"])
    if not p["filter"]:
        return members
    path, field, *_ = FILTERS[p["filter"]]
    return {
        k
        for k in members
        if any(d["nodes"][v][field] == p["value"] for v in walk(rel, {k}, path))
    }


def answer(d, p):
    rel = index(d)
    ids = walk(rel, qualify(d, rel, p), TARGETS[p["target"]][0])
    metric = (
        p["target"]
        if p["target"] in ("unused", "drawn", "mark", "face", "appraisal")
        else "count"
    )
    value = len(ids) if metric == "count" else sum(d["nodes"][k][metric] for k in ids)
    return sorted(ids), metric, value


def lit(s):
    return "'" + s.replace("'", "''") + "'"


def refs(d, p):
    # Compile evaluator queries from the design pattern, never from the selected answer IDs.
    name = d["nodes"][p["root"]]["label"]
    joins = ["objects z"]
    conds = ["z.label=" + lit(name)]
    triples = ["?z e:label " + json.dumps(name, ensure_ascii=False) + " ."]

    def route(start, rels, prefix):
        pos = start
        for j, rel in enumerate(rels):
            alias = prefix + str(j)
            joins.append(
                "JOIN links "
                + alias
                + " ON "
                + alias
                + ".src="
                + pos
                + " AND "
                + alias
                + ".rel="
                + lit(rel)
            )
            pos = alias + ".dst"
        return pos

    def path(seq):
        return "/".join("e:" + s for s in seq)

    hops = {
        "self": [],
        "direct": ["controlsDirectly"],
        "group": ["groupMember"],
        "children": ["controls"],
    }[p["scope"]]
    party = route("z.id", hops, "s")
    actor = "?z"
    if hops:
        actor = "?member"
        triples.append("?z " + path(hops) + " ?member .")
    if p["filter"]:
        f, field, *_ = FILTERS[p["filter"]]
        cond = [REL[k] for k in f]
        obj = route(party, cond, "c")
        joins.append("JOIN objects v ON v.id=" + obj)
        conds.append("v." + field + "=" + lit(p["value"]))
        triples.append(
            actor
            + " "
            + path(cond + [field])
            + " "
            + json.dumps(p["value"], ensure_ascii=False)
            + " ."
        )
    target = [REL[k] for k in TARGETS[p["target"]][0]]
    result = route(party, target, "t")
    triples.append(actor + " " + path(target + ["id"]) + " ?id .")
    return {
        "sql": "SELECT DISTINCT "
        + result
        + " AS id FROM "
        + " ".join(joins)
        + " WHERE "
        + " AND ".join(conds),
        "sparql": "SELECT DISTINCT ?id WHERE { " + " ".join(triples) + " }",
    }


def question(d, p):
    name = d["nodes"][p["root"]]["label"]
    scope = {
        "self": name + " alone",
        "direct": "only the direct subsidiaries of " + name,
        "children": "all direct and indirect subsidiaries of "
        + name
        + ", excluding the parent",
        "group": "the " + name + " group, including the parent",
    }[p["scope"]]
    target = TARGETS[p["target"]][2]
    if not p["filter"]:
        return f"For {scope}, what is the {target}?"
    condition = FILTERS[p["filter"]][3].format(x='"' + p["value"] + '"')
    return f"Within {scope}, consider only companies {condition}. What is the {target}?"


def perturb(d, case):
    # A source counterfactual kept out of the model transcript.
    change = case["perturb"]
    if "field" in change:
        nodes = d["nodes"].copy()
        for k in change["keys"]:
            nodes[k] = {**nodes[k], change["field"]: change["replacement"]}
        return {**d, "nodes": nodes}
    return {**d, "links": [r for r in d["links"] if r[3] != change["remove_ref"]]}


def create(d, rng):
    rel = index(d)
    roots = sorted(k for k, t in rel if t == "limit" and rel[k, t])
    combos = []
    for f, (path, field, domain, _) in FILTERS.items():
        for target, (terminal, other, _) in TARGETS.items():
            if domain == other:
                continue
            if (domain, other) == ("core", "lending"):
                continue
            options = []
            for root, scope in itertools.product(
                roots, ("children", "group", "direct")
            ):
                members = perimeter(rel, root, scope)
                if len(members) < 2:
                    continue
                choices = sorted(
                    {d["nodes"][k][field] for k in walk(rel, members, path)}
                )
                for val in choices:
                    p = dict(root=root, scope=scope, filter=f, value=val, target=target)
                    selected = qualify(d, rel, p)
                    ids = walk(rel, selected, terminal)
                    if not ids or ids == walk(rel, members, terminal):
                        continue
                    # Require that the entity restriction matters, too.
                    if (
                        ids
                        == walk(
                            rel,
                            (
                                qualify(d, rel, {**p, "scope": "group"})
                                if scope != "group"
                                else selected
                            ),
                            terminal,
                        )
                        and scope != "group"
                    ):
                        continue
                    options.append(p)
            if options:
                combos.append((f, target, options))
    rng.shuffle(combos)
    picked = []
    freq = Counter()
    for f, t, options in combos:
        if len(picked) >= 18:
            break
        if freq[f] >= 4 or freq[t] >= 3:
            continue
        best = min(freq[x["root"]] for x in options)
        p = rng.choice([x for x in options if freq[x["root"]] == best])
        picked.append(p)
        freq.update([f, t, p["root"]])
    assert len(picked) == 18
    for target in rng.sample(list(TARGETS), 6):
        eligible = [k for k in roots if walk(rel, {k}, TARGETS[target][0])]
        picked.append(
            dict(
                root=rng.choice(eligible),
                scope="self",
                filter=None,
                value=None,
                target=target,
            )
        )
    cases = []
    for j, p in enumerate(picked):
        ids, m, value = answer(d, p)
        if p["filter"]:
            path, field, domain, _ = FILTERS[p["filter"]]
            keys = [
                k
                for k in sorted(walk(rel, perimeter(rel, p["root"], p["scope"]), path))
                if d["nodes"][k][field] == p["value"]
            ]
            options = sorted(
                {
                    r[field]
                    for r in d["nodes"].values()
                    if r["type"] == d["nodes"][keys[0]]["type"]
                    and r[field] != p["value"]
                }
            )
            change = dict(field=field, keys=keys, replacement=rng.choice(options))
        else:
            # Reassign every selected target away from the seed (detaching links only).
            path = TARGETS[p["target"]][0]
            change = dict(
                remove_ref=next(
                    ref
                    for a, t, b, ref in d["links"]
                    if a == p["root"] and t == path[0]
                )
            )
            if answer(perturb(d, dict(perturb=change)), p)[2] == value:
                keys = walk(rel, {p["root"]}, path[:-1])
                for a, t, b, ref in d["links"]:
                    if a in keys and t == path[-1]:
                        change = dict(remove_ref=ref)
                        if answer(perturb(d, dict(perturb=change)), p)[2] != value:
                            break
        case = dict(
            key=f"Q{j+1:02}",
            kind="novel" if p["filter"] else "simple",
            status="answer",
            restricted=False,
            plan=p,
            ids=ids,
            measure=m,
            value=value,
            question=question(d, p),
            reference=refs(d, p),
            perturb=change,
        )
        case["alternate_ids"], _, case["alternate_value"] = answer(perturb(d, case), p)
        assert case["alternate_value"] != value
        cases.append(case)
    for j, attr in enumerate(
        ["audited annual revenue", "number of employees", "unpaid tax liability"]
    ):
        name = d["nodes"][rng.choice(roots)]["label"]
        cases.append(
            dict(
                key=f"Q{25+j}",
                kind="unsupported",
                restricted=False,
                status="unavailable",
                value=None,
                question=f"What is the {attr} of {name} as recorded by the bank?",
            )
        )
    for j, p in enumerate(rng.sample(picked[:18], 3)):
        cases.append(
            dict(
                key=f"Q{28+j}",
                kind="restricted",
                restricted=True,
                status="denied",
                value=None,
                question="For my assigned portfolio, " + question(d, p),
            )
        )
    assert len(set(c["question"] for c in cases)) == 30
    return cases


def verify(run, pack):
    d = read(run / "bank.json")
    assert sha(run / "bank.json") == sha(run / "verified.json")
    checked = check_parity(d)
    count = 0
    for case in pack:
        if case["status"] != "answer":
            continue
        for alt in (False, True):
            world = perturb(d, case) if alt else d
            ids, metric, v = answer(world, case["plan"])
            for arm in ARMS:
                lang = "sparql" if arm == "sparql" else "sql"
                e = Query(world, arm)
                q = handle(e, case["reference"][lang])
                assert "rows" in q and sorted(x[0] for x in q["rows"]) == ids, (
                    case["key"],
                    lang,
                    alt,
                    q,
                )
                if arm != "sparql":
                    e.db.close()
                count += 1
    print("Reference checks", count, "equal directed links", checked)


if __name__ == "__main__":
    run = Path(sys.argv[1])
    original = read(run / "freeze.json")
    assert hashes(HERE) == original["code"]
    if not (run / "questions.json").exists():
        seed = secrets.randbits(62)
        pack = create(read(run / "bank.json"), random.Random(seed))
        write(run / "seed.json", dict(seed=seed))
        write(run / "questions.json", pack)
    verify(run, read(run / "questions.json"))
