"""Offline, independent checks over retained traces. No library under test computes the expected answers."""

from functools import lru_cache

from rdflib import OWL, RDF, RDFS, Graph, Namespace

from .contract import DAY, MODEL, ROLES, ROOT, SOURCE, Halt, dump
from .tools import specifications


@lru_cache
def axioms():
    g = Graph()
    for name in ("finance", "fibo"):
        g.parse(ROOT / "esi" / f"{name}.ttl", format="turtle")
    return g


def eligible(ref, r):
    t = ref.split(":")[0]
    if t in ("lines", "parties"):
        return True
    if t == "marks":
        return r.get("mark_date") == DAY
    if t == "sureties":
        return r.get("expires", "") >= DAY
    if t == "pledges":
        return r.get("valued_on", "~") <= DAY
    if t == "ownership" and not {"holder", "investee", "right"} <= r.keys():
        return False
    return (
        t in ("ownership", "ceilings")
        and {"valid_from", "valid_until"} <= r.keys()
        and r["valid_from"] <= DAY <= (r["valid_until"] or "9999-12-31")
    )


def check_proofs(proofs, seen, role):
    g = axioms()
    ns = Namespace("https://example.org/esi/finance#")
    classes = {
        "lines": "CreditFacility",
        "marks": "DerivativePosition",
        "pledges": "Collateral",
        "sureties": "Guarantee",
        "ceilings": "RiskLimit",
    }
    expected_types = {}
    for ref, r in seen.items():
        t, identifier, *_ = ref.split(":")
        kind = (
            ("GroupParent" if r.get("is_parent") else "LegalEntity")
            if t == "parties"
            else classes.get(t)
        )
        if kind and eligible(ref, r):
            for superclass in g.objects(ns[kind], RDFS.subClassOf):
                target = str(superclass).removeprefix(str(ns))
                expected_types["type:" + identifier + ":" + target] = [ref]
    if {
        p: v["rows"] for p, v in proofs.items() if p.startswith("type:")
    } != expected_types:
        raise Halt("missing or invalid class proof")
    edges = {}
    for k, r in seen.items():
        if (
            k.startswith("ownership:")
            and {"valid_from", "valid_until", "holder", "investee", "right"} <= r.keys()
            and r["right"] == "control"
            and r["valid_from"] <= DAY <= (r["valid_until"] or "9999-12-31")
        ):
            edges.setdefault(r["holder"], set()).add(r["investee"])
    expected = set()
    for first, direct in edges.items():
        fringe = list(direct)
        while fringe:
            nxt = fringe.pop()
            pair = "controls:" + first + ":" + nxt
            if pair in expected:
                continue
            expected.add(pair)
            if role.indirect:
                fringe.extend(edges.get(nxt, ()))
    if {v for v in proofs if v.startswith("controls:")} != expected:
        raise Halt("missing or spurious inference")
    for name, p in proofs.items():
        if not p["rows"] or not set(p["rows"]) <= seen.keys():
            raise Halt("missing inference evidence")
        kind, start, target = name.split(":", 2)
        if kind == "controls":
            rules = ["controlsDirectly subPropertyOf controls"]
            if (ns.controlsDirectly, RDFS.subPropertyOf, ns.controls) not in g:
                raise Halt("wrong property")
            if len(p["rows"]) > 1:
                if (ns.controls, RDF.type, OWL.TransitiveProperty) not in g:
                    raise Halt("missing axiom")
                rules.append("controls TransitiveProperty")
            for k in p["rows"]:
                r = seen[k]
                if (
                    not k.startswith("ownership:")
                    or r["holder"] != start
                    or r["right"] != "control"
                    or not r["valid_from"] <= DAY <= (r["valid_until"] or "9999-12-31")
                ):
                    raise Halt("invalid path")
                start = r["investee"]
            if target != start or rules != p["axioms"]:
                raise Halt("invalid proof")
        elif kind == "type":
            ref = p["rows"][0]
            typ = {
                "parties": (
                    "GroupParent" if seen[ref].get("is_parent") else "LegalEntity"
                ),
                "lines": "CreditFacility",
                "marks": "DerivativePosition",
                "pledges": "Collateral",
                "sureties": "Guarantee",
                "ceilings": "RiskLimit",
            }[ref.split(":")[0]]
            options = {
                str(x).removeprefix(str(ns))
                for x in g.objects(ns[typ], RDFS.subClassOf)
            }
            if (
                target not in options
                or ref.split(":")[1] != start
                or p["axioms"] != [typ + " subClassOf " + target]
            ):
                raise Halt("invalid type proof")
        else:
            raise Halt("unknown inference")


def check_sequence(events):
    start = events[0]
    role = ROLES[start["role"]]
    arm = start["arm"]
    allowed = {t["name"] for t in specifications(arm)}
    requested = used = loads = tools = 0
    statements = set()
    ended = set()
    previous = None
    pages = completed = lookups = done = 0
    for e in events:
        tag = e["event"]
        if tag == "page":
            pages += 1
        if tag == "page_complete":
            completed += 1
        if tag == "identity":
            lookups += 1
        if tag == "identity_complete":
            done += 1
        if tag in ("page_complete", "identity_complete") and e["engine"] != (
            previous == "reason"
        ):
            raise Halt("missing reasoner evidence")
        previous = tag
        if tag == "request":
            requested += 1
            if used != requested - 1 or requested != e["step"]:
                raise Halt("request sequence")
        if tag == "usage":
            used += 1
            if (
                used != requested
                or used != e["step"]
                or e["model"] != MODEL
                or min(e["inputs"], e["outputs"]) < 0
            ):
                raise Halt("usage mismatch")
        if tag == "ontology_load":
            loads += 1
        if tag == "statement":
            if e["number"] in statements or e["source"] not in role.sources:
                raise Halt("invalid source")
            statements.add(e["number"])
        if tag == "statement_end":
            ended.add(e["number"])
        if tag == "tool":
            tools += 1
            if e["tool"] not in allowed or tools != used:
                raise Halt("tool drift")
        if tag == "measure" and arm != "E":
            raise Halt("metric leaked")
        if tag == "reason" and (arm == "A" or e["engine"] != "owlrl 7.6.2"):
            raise Halt("engine drift")
        if tag == "identity" and not role.identity:
            raise Halt("identity leaked")
    if (
        pages != completed
        or lookups != done
        or loads != int(arm != "A")
        or statements != ended
        or requested != used
        or used - tools not in (0, 1)
        or (events[-1]["reason"] == "answer" and used - tools != 1)
    ):
        raise Halt("incomplete trace")


def check_identity(matches, role, seen):
    for r in matches:
        if (
            "parties:" + r["kyc"] not in seen
            or SOURCE[r["directory"]] not in role.sources
        ):
            raise Halt("out-of-scope ID")
        base = r["directory"] + ":" + r["local_id"]
        ref = (
            "id:" + base
            if r["status"] == "matched"
            else "review:" + base + ":" + r["kyc"]
        )
        if r["ref"] != ref or r["status"] not in ("matched", "review"):
            raise Halt("invalid identity status")
        seen[ref] = r


def later_use(events):
    offered = {}
    used = set()
    for e in events:
        if e["event"] == "reason":
            offered = {
                p["id"]: p["id"].split(":", 2)[2]
                for p in e["inferences"]
                if p["id"].startswith("controls:") and len(p["rows"]) > 1
            }
        if e["event"] == "statement":
            used.update(k for k, x in offered.items() if x in dump(e["query"]))
        if e["event"] == "identity":
            used.update(
                k
                for k, x in offered.items()
                if any(r["kyc"] == x for r in e["matches"])
            )
    return sorted(used)
