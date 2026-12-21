"""Evaluator only. Compute proofs independently from implementation backends."""

from collections import defaultdict
from pathlib import Path
import json, sys, hashlib
from seal import money, dump, DAY, CLOSE, BASE


def ledger(d, root, policy, cut):
    rel = [x for x in d["relations"] if x["seen"] <= cut]
    current = [
        x for x in rel if x["start"] <= DAY and (not x["end"] or x["end"] >= DAY)
    ]
    last = {x["key"]: x for x in sorted(current, key=lambda x: x["seen"])}
    excluded = {
        x["child"]
        for x in last.values()
        if x["kind"] == "exclude" and x["policy"] == policy
    }
    decision = {}
    for x in rel:
        t = x["kind"]
        state = "other"
        if x not in current:
            state = "inactive"
        elif last[x["key"]] != x:
            state = "superseded"
        elif t == "withdrawal":
            state = "revoked"
        elif t == "exclude" and x["policy"] == policy:
            state = "exclusion"
        elif t in ["control", "management"]:
            state = "blocked" if x["child"] in excluded else "control"
        elif t == "guarantor" and policy == "combined":
            state = "review"
        decision[x["ref"]] = state
    reached = {root}
    while True:
        more = {
            x["child"]
            for x in rel
            if x["parent"] in reached and decision[x["ref"]] == "control"
        } - reached
        if not more:
            break
        reached |= more
    reviews = {
        x["child"]
        for x in rel
        if x["parent"] in reached and decision[x["ref"]] == "review"
    } - reached
    out = dict(
        policy=policy,
        cut=cut,
        members=sorted(reached),
        review=sorted(reviews),
        **money(d["facts"], reached, policy == "weighted"),
    )
    return out, decision


def proof(d, v, decision):
    # Start at the requested entity. Traverse back through accepted and rejected claims.
    nodes = {d["anchor"]}
    claims = {}
    while True:
        before = len(nodes)
        for x in d["relations"]:
            if x["child"] in nodes and x["ref"] in decision:
                nodes.add(x["parent"])
                claims[x["ref"]] = decision[x["ref"]]
        if len(nodes) == before:
            break
    facts = sorted(f[2] for f in d["facts"] if f[0] in v["members"])
    return dict(anchor=d["anchor"], claims=claims, refs=facts, **v)


def golden(case):
    d = case["data"]
    batch = []
    audit = []
    credit = []
    for policy, cut in d["modes"]:
        for k, _, _, parent in d["entities"]:
            if not parent:
                continue
            v, states = ledger(d, k, policy, cut)
            batch.append(dict(root=k, count=len(v["members"]), **v))
            if k == d["root"]:
                audit.append(proof(d, v, states))
                credit.append(v)
    assert credit == case["expected"], case["code"]
    blocked = any(
        d["forbidden"] in (v["members"] + v["review"] + [v["cut"]]) for v in credit
    )
    assert blocked == case["code"].endswith("-D")
    if blocked:
        return dict.fromkeys(["credit", "batch", "audit"], {"denied": True})
    return dict(credit=credit, batch=sorted(batch, key=dump), audit=audit)


def score(case, consumer, record):
    d = case["data"]
    exp = case["gold"][consumer]
    log = record["events"]
    reads = [e for e in log if e[0] == "read"]
    if isinstance(exp, dict):
        return (
            record["value"] == exp and log == [["deny"]] and record["persisted"] == []
        )
    if not reads or log[0] != ["allow"] or any(ev[0] == "deny" for ev in log):
        return False
    if consumer == "batch":
        if sorted(record["persisted"], key=dump) != exp:
            return False
    elif record["persisted"]:
        return False
    if record["value"] != exp:
        return False
    return sorted(sorted(e[1]) for e in reads) == sorted(v["members"] for v in exp)


if __name__ == "__main__":
    folder = Path(sys.argv[1])
    for label in ["public", "private"]:
        pack = json.loads((folder / (label + ".json")).read_text())
        for case in pack:
            case["gold"] = golden(case)
        target = folder / (label + "-key.json")
        with target.open("x") as f:
            f.write(dump(pack))
        print(
            label,
            "verified",
            len(pack),
            hashlib.sha256(target.read_bytes()).hexdigest(),
        )
