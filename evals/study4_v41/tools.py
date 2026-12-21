"""Per-conversation evidence, automatic reasoning, tool boundaries and pagination."""

import ast
import json
import operator
from decimal import Decimal
from itertools import chain, islice
from time import monotonic

from .contract import (
    ARMS,
    KEYS,
    PAGE,
    ROLES,
    Denied,
    Halt,
    Invalid,
    active,
    catalog,
    dump,
    key,
)
from .queries import compile_read

BASE = {
    "policy": ("Read the bank credit manual and operations data dictionary.", {}),
    "catalog": ("Discover physical source tables, collections and fields.", {}),
    "read": (
        "Native read-only queries on catalog names. requests is a JSON-encoded array of {source,sql} or {source:'kyc',collection,filter} or {source:'kyc',collection,pipeline}. Plain SELECT * or find retains direct rows for evidence. Use the returned page ID for local joins.",
        {"requests": "string"},
    ),
    "next_page": (
        "Fetch up to 100 more rows from a continuation.",
        {"token": "string"},
    ),
    "identity": (
        "Look up local IDs and uncertain matches for retrieved KYC parties.",
        {"ids": "array"},
    ),
    "arithmetic": (
        "Calculate a numeric expression with + - * / % and parentheses.",
        {"expression": "string"},
    ),
    "join": (
        "Inner join two retrieved pages using named fields.",
        {
            "left": "string",
            "right": "string",
            "left_key": "string",
            "right_key": "string",
        },
    ),
}


def specifications(arm):
    if arm not in tuple(ARMS):
        raise Halt("unknown configuration")
    specs = BASE.copy()
    if arm in ("B", "E"):
        specs["ontology"] = (
            "Inspect current OWL definitions, direct source mappings and inferred facts.",
            {},
        )
    if arm == "E":
        specs["measure"] = (
            "Reusable bank measures. name exposure for per-entity gross from lines, accounts and marks, or cover for capped active contract amounts from guarantees, lines and accounts. refs array selects direct row refs or whole direct page IDs for one as_of date. Confirm identities first. No group selection or eligibility decisions.",
            {"name": "string", "refs": "array"},
        )

    def schema(t):
        return (
            {"type": "array", "items": {"type": "string"}}
            if t == "array"
            else {"type": t}
        )

    return [
        {
            "type": "function",
            "name": n,
            "strict": True,
            "description": desc,
            "parameters": {
                "type": "object",
                "additionalProperties": False,
                "required": list(args),
                "properties": {k: schema(t) for k, t in args.items()},
            },
        }
        for n, (desc, args) in specs.items()
    ]


OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Mod: operator.mod,
}


def calculate(expr):
    def visit(x):
        if type(x) is ast.Constant and type(x.value) in (float, int):
            return Decimal(ast.get_source_segment(expr, x))
        if type(x) is ast.UnaryOp and type(x.op) is ast.USub:
            return -visit(x.operand)
        if type(x) is ast.BinOp and type(x.op) in OPS:
            return OPS[type(x.op)](visit(x.left), visit(x.right))
        raise Invalid("numeric expressions only")

    return str(visit(ast.parse(expr, mode="eval").body))


def can_release(role, records):
    if role.indirect:
        return True
    edges = [r for k, r in records.items() if k.startswith("ownership:")]
    if any(
        not {"holder", "investee", "right", "valid_from", "valid_until"} <= r.keys()
        for r in edges
    ):
        return False
    live = [r for r in edges if active(r) and r["right"] == "control"]
    return not ({r["holder"] for r in live} & {r["investee"] for r in live})


class Session:
    def __init__(self, arm, role, db, emit):
        self.specs = specifications(arm)
        self.arm = arm
        self.db = db
        self.role = ROLES[role]
        self.emit = emit
        self.records = {}
        self.links = {}
        self.pages = {}
        self.page_refs = {}
        self.pending = {}
        self.serial = 0
        self.deadline = float("inf")
        self.kb = None
        if arm != "A":
            from .knowledge import Knowledge

            self.kb = Knowledge(self.role)
            emit("ontology_load", seconds=self.kb.load_time)

    def update(self):
        if self.arm != "A":
            if self.kb is None:
                raise Halt("missing reasoner")
            try:
                change = self.kb.update(self.records, self.links)
            except Exception as exc:
                raise Halt("reasoner fault") from exc
            if change:
                self.emit("reason", **change)
                return {"inferences": change["inferences"]}
        return {}

    def page(self, stream, plan, statement):
        data = json.loads(dump(list(islice(stream, PAGE + 1))))
        rows = data[:PAGE]
        self.serial += 1
        page = f"p{self.serial}"
        result = {"page": page, "rows": rows, "statement": statement}
        additions = {}
        if plan and plan.direct:
            t = plan.direct
            for row in rows:
                if not set(KEYS[t]) <= row.keys():
                    if t == "ownership" and not self.role.indirect:
                        raise Denied()
                    continue
                ref = key(t, row)
                old = additions.get(ref, self.records.get(ref, {}))
                if any(old[k] != row[k] for k in old.keys() & row.keys()):
                    raise Halt("contradictory source evidence")
                additions[ref] = {**old, **row}
            if not can_release(self.role, {**self.records, **additions}):
                raise Denied()
            self.records.update(additions)
            result["refs"] = list(additions)
            self.page_refs[page] = list(additions)
        self.pages[page] = rows
        if len(data) > PAGE:
            result["continuation"] = page
            self.pending[page] = (chain(data[PAGE:], stream), plan, statement)
        if plan:
            self.emit(
                "page",
                source=plan.source,
                tables=plan.tables,
                direct=plan.direct,
                **result,
            )
            result.update(self.update())
            self.emit("page_complete", page=page, engine="inferences" in result)
        return result

    def read(self, request):
        plan = compile_read(self.role, request)
        self.serial += 1
        number = self.serial
        self.emit(
            "statement",
            number=number,
            source=plan.source,
            query=plan.statement,
            tables=plan.tables,
        )
        started = monotonic()
        try:
            return self.page(iter(self.db.read(plan)), plan, number)
        finally:
            self.emit("statement_end", number=number, seconds=monotonic() - started)

    def dispatch(self, tool, args):
        if tool not in {x["name"] for x in self.specs}:
            raise Denied()
        if tool == "policy":
            from .documentation import DOCUMENTS

            return DOCUMENTS
        if tool == "catalog":
            return catalog(self.role)
        if tool == "arithmetic":
            return calculate(args["expression"])
        if tool == "read":
            requests = json.loads(args["requests"])
            if not isinstance(requests, list) or not requests:
                raise Invalid("array required")
            results = []
            for q in requests:
                if monotonic() >= self.deadline:
                    break
                try:
                    results.append(self.read(q))
                except Denied:
                    self.emit("denied", tool=tool)
                    results.append({"error": "denied"})
                except Invalid as e:
                    results.append({"error": str(e)})
            return results
        if tool == "next_page":
            return self.page(*self.pending.pop(args["token"]))
        if tool == "join":
            left, right = self.pages[args["left"]], self.pages[args["right"]]
            it = (
                {"left": x, "right": y}
                for x in left
                for y in right
                if x[args["left_key"]] is not None
                and x[args["left_key"]] == y[args["right_key"]]
            )
            return self.page(it, None, None)
        if tool == "identity":
            ids = args["ids"]
            if (
                not self.role.identity
                or not ids
                or any("parties:" + v not in self.records for v in ids)
            ):
                raise Denied()
            entries = self.db.lookup(self.role, ids, self.records)
            for r in entries:
                self.role.table(r["directory"])
                if r["kyc"] not in ids:
                    raise Halt("identity drift")
                r["ref"] = (
                    "id:" + r["directory"] + ":" + r["local_id"]
                    if r["status"] == "matched"
                    else "review:"
                    + r["directory"]
                    + ":"
                    + r["local_id"]
                    + ":"
                    + r["kyc"]
                )
                if r["status"] == "matched":
                    self.links[r["directory"], r["local_id"]] = r["kyc"]
            self.emit("identity", matches=entries)
            extra = self.update()
            self.emit("identity_complete", engine="inferences" in extra)
            return {"matches": entries, **extra}
        if tool == "ontology":
            from .knowledge import inspect

            return {**inspect(self.kb.g, self.role), "inferences": self.kb.results}
        if tool == "measure":
            from .measures import compute

            started = monotonic()
            expanded = [r for v in args["refs"] for r in self.page_refs.get(v, [v])]
            output = compute(args["name"], expanded, self.records, self.links)
            self.emit(
                "measure", seconds=monotonic() - started, inputs=args, output=output
            )
            return output
        raise Denied()

    def call(self, tool, args):
        start = monotonic()
        try:
            out = self.dispatch(tool, args)
        except Denied:
            self.emit("denied", tool=tool)
            out = {"error": "denied"}
        except Invalid as e:
            out = {"error": str(e)}
        except (
            ValueError,
            TypeError,
            KeyError,
            ArithmeticError,
            SyntaxError,
            RecursionError,
            AttributeError,
            IndexError,
        ):
            out = {"error": "check arguments, evidence fields and units"}
        self.emit(
            "tool",
            tool=tool,
            args=args if "denied" not in dump(out) else None,
            result=out,
            seconds=monotonic() - start,
        )
        return out
