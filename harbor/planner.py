"""Non-executable expression language over declared semantic relations."""

from __future__ import annotations

import operator
import re
from collections import defaultdict
from datetime import date
from itertools import product
from math import prod
from statistics import median
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from . import credit_catalog
from .contract import DIRS, FIELDS, INTS, MONTHS, START, canonical, require
from .edition import current as policy_settings
from .native import check_name
from .semantics import unique
from .stream import Stream
from .vocabulary import check_identifiers, code

NATIVE = set(credit_catalog.BINDINGS["units"]["native"])
REPORTING = set(credit_catalog.BINDINGS["units"]["reporting"])
FACTS = set(FIELDS) | set(credit_catalog.VIEWS) | {"groups", "allocations", "movements"}
PROTECTED = {
    "bounds",
    "authority",
    "may_miss",
    "tax_id",
    "tax_no",
    "tax_ref",
    "fiscal_code",
}
DECISIONS = {"limit_usd", "headroom_usd", "cap", "breach", "utilization"}
NESTED = {
    "any",
    "every",
    "none",
    "sum",
    "count",
    "avg",
    "min",
    "max",
    "median",
    "distinct",
    "argmin",
    "argmax",
}
SIMPLE = {
    "eq": operator.eq,
    "ne": operator.ne,
    "lt": operator.lt,
    "le": operator.le,
    "gt": operator.gt,
    "ge": operator.ge,
    "add": operator.add,
    "sub": operator.sub,
    "mul": operator.mul,
    "div": operator.truediv,
    "contains": lambda a, b: (
        str(b).casefold() in a.casefold() if isinstance(a, str) else b in a
    ),
    "days": lambda a, b: (date.fromisoformat(a) - date.fromisoformat(b)).days,
}
OPS = (
    NESTED
    | set(SIMPLE)
    | {"and", "or", "not", "missing", "if", "in", "abs", "first", "coalesce"}
)
DEFAULTS = {
    "parties": "party name country activity root grade grade_issue gross_usd known_usd attribution_issue",
    "groups": "party name country region activity section grade band grade_issue members gross_usd known_usd attribution_issue",
    "accounts": "account owner currency balance branch product basis",
    "lines": "facility owner currency committed maturity shared gross_usd joint_owner",
    "allocations": "facility branch drawn_usd allocated_usd",
    "postings": "account seq booked currency delta event_type",
}


def fields(t):
    if t in credit_catalog.VIEWS:
        return set(credit_catalog.VIEWS[t].split())
    derived = credit_catalog.BINDINGS["derived"]
    if t == "groups":
        return fields("parties") | set(derived["groups"].split())
    base = set(FIELDS.get(t, [])) | set(derived.get(t, "").split())
    if t in DIRS.values():
        base.add("identity")
    if t == "parties":
        base.update(("grade_issue", "attribution_issue"))
    if t in (
        "postings",
        "accounts",
        "lines",
        "trades",
        "marks",
        "sureties",
        "ratings",
        "limits",
        *DIRS.values(),
    ):
        base.add("owner")
    if t.endswith("_register"):
        base.add("status")
    return base - PROTECTED


RELS = credit_catalog.BINDINGS["relations"]


def field_type(source, name):
    """Type of a non-null value in a report row, not in its evidence record."""
    if name == "sites":
        return "list"
    if name in {
        "is_root",
        "standalone",
        "shared",
        "attributed",
        "overdraft",
        "syndicated",
        "discrepancy",
        "lending",
        "trading",
        "subsidiary",
        "cycle",
        "replaceable",
        "common_control",
        "connected",
        "reportable",
        "offset_verified",
    }:
        return "boolean"
    if (
        name in INTS
        or name in credit_catalog.NUMBERS
        or name
        in {
            "claims",
            "members",
            "acquired_members",
            "grade_order",
            "allocated_balance",
        }
        or name.endswith(("_count", "_minor"))
        or (source, name) == ("protection", "obligations")
    ):
        return "integer"
    if name == "usd" or name.endswith(("_usd", "_pct")):
        return "number"
    return "text"


class OperandError(ValueError):
    """Safe operator diagnostics. Never include submitted values or records."""


def operand_type(value, bindings):
    if isinstance(value, str):
        if value.startswith("$"):
            var, field = split(value)
            return field_type(bindings[var], field)
        return "text"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, (int, float)):
        return "number"
    if isinstance(value, list) and value:
        if value[0] in {
            "count",
            "sum",
            "avg",
            "median",
            "abs",
            "days",
            "add",
            "sub",
            "div",
            "mul",
        }:
            return "number"
        if value[0] in {
            "and",
            "or",
            "eq",
            "ne",
            "le",
            "lt",
            "ge",
            "gt",
            "missing",
            "not",
            "in",
            "contains",
            "any",
            "every",
            "none",
        }:
            return "boolean"
    # A null or data-dependent expression may have no known type until execution.
    return None


def check_operands(op, args, bindings):
    left = operand_type(args[0], bindings)
    if op == "contains" and left not in (None, "text", "list"):
        raise OperandError(
            f"contains requires text or a list as its first operand, got {left}."
        )
    if op in {"lt", "le", "gt", "ge"}:
        right = operand_type(args[1], bindings)
        if left and right and left != right and {left, right} != {"integer", "number"}:
            raise OperandError(f"{op} cannot order {left} and {right} values.")
    if op in {"and", "or", "not", "if"}:
        for arg in args[:1] if op == "if" else args:
            check_predicate(arg, bindings)
    if op in {"add", "sub", "mul", "div", "abs", "days"}:
        for arg in args:
            kind = operand_type(arg, bindings)
            if kind is None:
                continue
            if op == "days":
                if kind != "text":
                    raise OperandError("days requires two ISO date strings.")
            elif kind not in ("integer", "number"):
                raise OperandError(f"{op} requires numeric operands, got {kind}.")


def check_predicate(expr, bindings):
    kind = operand_type(expr, bindings)
    if kind not in (None, "boolean"):
        raise OperandError(f"A predicate requires a boolean value, got {kind}.")


def legacy_obligations(expr):
    if not isinstance(expr, list) or not expr:
        return False
    return (
        isinstance(expr[0], str)
        and expr[0] in NESTED | {"first"}
        and len(expr) > 1
        and isinstance(expr[1], str)
        and expr[1].split(".")[-1] == "obligations"
    ) or any(legacy_obligations(v) for v in expr[1:])


def safe_credit_measure(source, measure, select):
    # Each permitted grain is unique. Shared limits, guarantees, caps,
    # cross-currency arithmetic and untyped expressions are excluded.
    allowed = {
        "facility_capacity": {
            "commitment_minor",
            "drawn_minor",
            "available_minor",
            "reserved_minor",
            "excess_minor",
        },
        "credit_obligations": {"principal_minor", "bank_principal_minor"},
        "counterparty_risk": {"positive_minor", "signed_minor", "trade_count"},
    }
    return (
        len(measure) == 2
        and measure[0] in ("sum", "avg", "min", "max")
        and isinstance(select.get(measure[1]), str)
        and select[measure[1]].removeprefix("$") in allowed.get(source, set())
    )


class Plan(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    release: str
    source: str
    as_of: str
    known_at: str | None = None
    reporting: Literal["current", "reconstructed", "restated"] = "reconstructed"
    cutoff: str | None = None
    since: str | None = None
    membership_at: str | None = None
    date_basis: Literal["booking", "value"] = "booking"
    subjects: list[str] = Field(default_factory=list, max_length=500)
    reduction_pct: int | None = Field(None, ge=0, le=100)
    subject_scope: Literal["exact", "group_members", "provider"] = "exact"
    where: Any = True
    select: dict[str, Any] = Field(default_factory=dict)
    group_by: list[str] = Field(default_factory=list)
    measures: dict[str, list] = Field(default_factory=dict)
    derive: dict[str, list] = Field(default_factory=dict)
    order: list[str] = Field(default_factory=list)
    rank_by: str | None = None
    interpretation: str = Field(min_length=1, max_length=2400)
    clauses: dict[str, str] = Field(default_factory=dict)
    parent_ticket: str | None = None
    page_size: int = Field(10, ge=1, le=100)

    @model_validator(mode="after")
    def validate_plan(self):
        check_name(self.release)
        from .operational import enabled, stamp, supported

        require(
            enabled() or (self.reporting == "reconstructed" and not self.cutoff),
            "operational reports disabled",
        )
        if self.cutoff:
            stamp(self.cutoff)
        require(
            self.source in FACTS and supported(self.as_of),
            "choose a published source and close",
        )
        if self.reduction_pct is not None:
            require(
                self.source in ("groups", "parties")
                and not self.measures
                and not self.derive
                and not set(self.select)
                & {
                    "reduction_usd",
                    "hypothetical_usd",
                    "projected_headroom_usd",
                    "projected_breach",
                },
                "choose unaggregated company or group exposure for a scenario",
            )
        if self.source in credit_catalog.VIEWS:
            require(
                credit_catalog.expanded(self.release)
                and not self.since
                and not self.membership_at,
                "choose a credit release and a published close",
            )
            require(
                all(
                    m
                    and (
                        m[0] in ("count", "distinct")
                        or safe_credit_measure(self.source, m, self.select)
                    )
                    for m in self.measures.values()
                ),
                "shared or overlapping amounts support counts only. Select an additive field at its own grain in one currency",
            )
        if credit_catalog.expanded(self.release):
            require(
                not any(
                    legacy_obligations(expr)
                    for expr in [self.where, *self.select.values()]
                ),
                "choose credit_obligations or co_borrowers",
            )
        if self.subject_scope == "provider":
            require(
                self.source == "protection" and self.subjects,
                "select guarantors for a protection report",
            )
        if self.subject_scope == "group_members":
            require(
                self.source in ("parties", "allocations") and self.subjects,
                "group_members needs selected parties and a party or allocation report",
            )
        for d in (self.known_at, self.since, self.membership_at):
            if d:
                require(
                    START <= d <= MONTHS[-1] and date.fromisoformat(d).isoformat() == d,
                    "date",
                )
        require(
            (self.since or START) <= self.as_of
            and (self.known_at or self.as_of)
            >= max(self.as_of, self.membership_at or self.as_of),
            "invalid time bounds",
        )
        require(
            self.membership_at in (None, self.as_of)
            or self.source
            in ("postings", "accounts", "parties", "groups", "movements"),
            "unsupported restatement grain",
        )
        if not self.select:
            self.select = {
                k: "$" + k
                for k in DEFAULTS.get(
                    self.source, " ".join(sorted(fields(self.source)))
                ).split()
                if k not in DECISIONS
            }
        require(len(canonical(self.model_dump())) < 30000, "plan too large")
        require(
            all(
                re.fullmatch("[A-Za-z][A-Za-z0-9_]{0,63}", k)
                for k in [*self.select, *self.measures, *self.derive]
            ),
            "invalid label",
        )
        bindings = {"row": self.source}
        for expr in [self.where, *self.select.values()]:
            validate(expr, bindings, 0)
        check_predicate(self.where, bindings)
        self.where = resolve_codes(self.where, bindings, self.as_of)
        self.select = {
            k: resolve_codes(expr, bindings, self.as_of)
            for k, expr in self.select.items()
        }
        require(
            set(self.group_by) <= set(self.select)
            and (not self.group_by or self.measures),
            "grouping",
        )
        require(not set(self.measures) & set(self.group_by), "duplicate group column")
        for m in self.measures.values():
            require(
                1 <= len(m) <= 3
                and m[0]
                in (
                    "sum",
                    "count",
                    "distinct",
                    "min",
                    "max",
                    "median",
                    "avg",
                    "percentile",
                    "book_share",
                    "peer_share",
                ),
                "invalid aggregate",
            )
            if m[0] == "count":
                require(
                    len(m) == 1,
                    'A row count is ["count"]. Put the qualification in where, or use a filtered relationship count.',
                )
            if m[0] != "count":
                require(len(m) >= 2 and m[1] in self.select, "unknown measure input")
            if m[0] == "sum":
                expr = self.select[m[1]]
                if isinstance(expr, list):
                    names = canonical(expr)
                    require(
                        not any(
                            x in names
                            for x in (
                                "collateral_usd",
                                "pledges",
                                "obligations",
                                "group_movement_minor",
                                "members",
                                'group"',
                                "ancestors",
                                "children",
                                "descendants",
                                "parent_group",
                                "holders",
                                'company"',
                                'accounts"',
                            )
                        ),
                        "choose distinct fact grain before adding overlapping values",
                    )
                require(
                    expr
                    not in ("$group_movement_minor", "$limit_usd", "$headroom_usd"),
                    "nonadditive scope",
                )
            if m[0] == "sum" and self.source in (
                "marks",
                "statements",
                "fx",
                "pledges",
            ):
                snapshot = "close_day" if self.source == "statements" else "valued"
                require(
                    any(self.select[label] == "$" + snapshot for label in self.group_by)
                    or self.since == self.as_of,
                    "group snapshots by valuation date",
                )
            if m[0] == "percentile":
                require(len(m) == 3 and 0 <= m[2] <= 1, "percentile")
        keys = (
            set(self.measures) | set(self.group_by)
            if self.measures
            else set(self.select)
        )
        for k, m in self.derive.items():
            require(
                k not in keys
                and len(m) == 3
                and m[0] in ("add", "sub", "mul", "div")
                and all(isinstance(x, (int, float)) or x in keys for x in m[1:]),
                "derived arithmetic",
            )
            keys.add(k)
        require(
            (
                all(k.lstrip("-") in keys for k in self.order + [self.rank_by] if k)
                if self.rank_by
                else all(k.lstrip("-") in keys for k in self.order)
            ),
            "ordering field",
        )
        return self


def validate(expr, bindings, depth):
    require(depth < 16, "expression nesting")
    if isinstance(expr, str) and expr.startswith("$"):
        var, field = split(expr)
        require(
            var in bindings and field in fields(bindings[var]),
            "unavailable field " + expr,
        )
        return
    if not isinstance(expr, list):
        require(
            expr is None or isinstance(expr, (str, float, int, bool)), "invalid operand"
        )
        return
    require(
        expr and isinstance(expr[0], str) and expr[0] in OPS, "unsupported operator"
    )
    op, *args = expr
    if op in ("eq", "ne", "le", "lt", "ge", "gt", "in"):
        for i, v in enumerate(args):
            if (
                not isinstance(v, str)
                or not v.startswith("$")
                or split(v)[1] != "booked"
            ):
                continue
            if any(
                isinstance(other, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", other)
                for other in args
            ):
                require(
                    (i == 0 and op in ("ge", "lt")) or (i == 1 and op in ("le", "gt")),
                    "booked is a UTC timestamp. Use since and as_of for inclusive dates or a half-open range from ge the first day to lt the following day.",
                )
    if op in ("eq", "ne", "le", "lt", "ge", "gt", "in") and None in args:
        raise ValueError(
            'A comparison to null cannot establish a match. Use ["missing","$field"] or its negation. Active accounts already exclude closed instruments.'
        )
    if op in NESTED | {"first"}:
        require(
            len(args) in (3, 4)
            and isinstance(args[1], str)
            and args[1] not in bindings,
            "relation binding",
        )
        rel, var, sub = args[:3]
        require(
            op not in ("argmin", "argmax") or len(args) == 4,
            "supply comparison and return fields",
        )
        label, name = rel.split(".", 1) if "." in rel else ("row", rel)
        require(
            label in bindings and name in RELS.get(bindings[label], {}),
            "invalid join " + rel,
        )
        bind = {**bindings, var: RELS[bindings[label]][name]}
        validate(sub, bind, depth + 1)
        if op in ("any", "every", "none"):
            check_predicate(sub, bind)
        if op == "count":
            # Count counts rows, including false or null projections. Only the
            # optional fifth argument qualifies a related row.
            require(
                sub is True
                or (
                    isinstance(sub, str)
                    and sub.startswith("$")
                    and split(sub)[1]
                    not in {
                        "approved",
                        "disputed",
                        "is_root",
                        "standalone",
                        "overdraft",
                        "shared",
                        "attributed",
                        "breach",
                    }
                ),
                'Use ["count",relation,variable,true] for all related rows. For qualifying rows put the condition last as ["count",relation,variable,true,predicate].',
            )
        if len(args) == 4:
            require(op not in ("any", "every", "none"), "extra predicate")
            validate(args[3], bind, depth + 1)
            if op not in ("argmin", "argmax"):
                check_predicate(args[3], bind)
    else:
        require(
            (
                len(args) == 2
                if op in SIMPLE
                else (
                    len(args) == 1
                    if op in ("not", "missing", "abs")
                    else len(args) == 3 if op == "if" else len(args) >= 2
                )
            ),
            "operator arity",
        )
        for a in args:
            validate(a, bindings, depth + 1)
        check_operands(op, args, bindings)
        if op in {"eq", "ne", "lt", "le", "gt", "ge", "in"}:
            check_identifiers(args)


def resolve_codes(expr, bindings, day):
    """Resolve literals only in typed predicates. Never rewrite native fields or labels."""
    if not isinstance(expr, list):
        return expr
    op, *args = expr
    if op in NESTED | {"first"}:
        rel, var = args[:2]
        parent, name = rel.split(".", 1) if "." in rel else ("row", rel)
        child = {**bindings, var: RELS[bindings[parent]][name]}
        return [op, rel, var, *(resolve_codes(a, child, day) for a in args[2:])]
    args = [resolve_codes(a, bindings, day) for a in args]
    if op in ("eq", "ne", "in"):
        for i in range(1) if op == "in" else range(2):
            ref = args[i]
            if not isinstance(ref, str) or not ref.startswith("$"):
                continue
            var, field = split(ref)
            if bindings[var] not in ("groups", "parties") or field not in (
                "kind",
                "country",
                "activity",
                "band",
                "region",
            ):
                continue
            for j, v in enumerate(args):
                if (
                    j != i
                    and v is not None
                    and not isinstance(v, list)
                    and not (isinstance(v, str) and v.startswith("$"))
                ):
                    args[j] = code(field, v, day)
    return [op, *args]


def split(s):
    return s[1:].split(".", 1) if "." in s else ("row", s[1:])


def total(op, vs):
    if op == "count":
        return len(vs)
    if any(v is None for v in vs):
        return None
    if op == "distinct":
        return len(set(map(canonical, vs)))
    if op == "sum":
        return sum(vs) if vs else policy_settings["rules"]["aggregate"]["emptySum"]
    if not vs:
        return None
    if op == "first":
        require(len(vs) == 1, "nonunique relation")
        return vs[0]
    return {"avg": lambda r: sum(r) / len(r), "min": min, "max": max, "median": median}[
        op
    ](vs)


def boolean(v):
    require(v is None or type(v) == bool, "boolean predicate required")
    return v


def kleene(op, values):
    for v in values:
        boolean(v)
    if op == "none":
        x = kleene("any", values)
        return None if x is None else not x
    yes = op in ("any", "or")
    if yes in values:
        return yes
    return None if None in values else not yes


def calculate(op, a, b):
    if a is None or b is None or (op == "div" and b == 0):
        return None
    if op == "contains":
        require(
            isinstance(a, (str, list, tuple, set)), "contains requires text or a list"
        )
    if op in ("add", "sub", "mul", "div"):
        require(
            type(a) in (int, float) and type(b) in (int, float), "numeric operation"
        )
    return SIMPLE[op](a, b)


class Evaluation:
    def __init__(self, world):
        self.w = world
        self.choices = {}
        self.pending = set()

    def relation(self, obj, name):
        rel = self.w.links[obj["_key"]][name]
        if obj["_key"][0] not in ("groups", "parties"):
            return rel
        ids = {obj["party"]}
        if obj["_key"][0] == "groups" and name in (
            "lines",
            "sureties",
            "trades",
            "accounts",
            "postings",
        ):
            ids.update(self.w.desc[obj["party"]])
        extra = []
        for k in ids:
            for key in self.w.unknown.get((k, name), ()):
                row = self.w.byid[key]
                var = row.get("_choice")
                if var not in self.choices:
                    self.pending.add(var)
                elif self.choices[var] in ids:
                    extra.append(row)
        return unique([*rel, *extra]) if extra else rel

    def expr(self, x, b):
        if isinstance(x, str) and x.startswith("$"):
            var, field = split(x)
            return b[var].get(field)
        if not isinstance(x, list):
            return x
        op, *args = x
        if op in NESTED | {"first"}:
            rel, var, sub = args[:3]
            src, name = rel.split(".", 1) if "." in rel else ("row", rel)
            rows = self.relation(b[src], name)
            incomplete = name in b[src].get("_uncertain_relations", ())
            if incomplete and op not in ("any", "every", "none"):
                return None
            if op in ("argmin", "argmax"):
                scored = [(self.expr(sub, {**b, var: r}), r) for r in rows]
                if not scored or any(v is None for v, r in scored):
                    return None
                units = set().union(
                    *(self.units(sub, {**b, var: r}) for v, r in scored)
                )
                require(len(units) <= 1, "mixed currency comparison")
                chosen = (min if op == "argmin" else max)(v for v, r in scored)
                return sorted(
                    [
                        self.expr(args[3], {**b, var: r})
                        for v, r in scored
                        if v == chosen
                    ],
                    key=canonical,
                )
            values = [None] if incomplete else []
            curr = set()
            for row in rows:
                child = {**b, var: row}
                if len(args) > 3:
                    good = boolean(self.expr(args[3], child))
                    if good is None:
                        return None
                    if not good:
                        continue
                if op not in ("any", "every", "none", "count", "distinct"):
                    curr.update(self.units(sub, child))
                values.append(self.expr(sub, child))
            require(
                len(curr) <= 1 or op in ("any", "every", "none", "count"),
                "mixed native currencies",
            )
            return (
                kleene(op, values)
                if op in ("any", "every", "none")
                else total(op, values)
            )
        if op == "if":
            v = boolean(self.expr(args[0], b))
            return None if v is None else self.expr(args[1 if v else 2], b)
        vs = [self.expr(a, b) for a in args]
        if op in ("and", "or"):
            return kleene(op, vs)
        if op == "not":
            return None if vs[0] is None else not boolean(vs[0])
        if op == "missing":
            return vs[0] is None
        if op == "abs":
            return abs(vs[0]) if vs[0] is not None else None
        if op == "in":
            return None if vs[0] is None else vs[0] in vs[1:]
        if op == "coalesce":
            return next((v for v in vs if v is not None), None)
        if op in ("add", "sub", "mul", "div", "gt", "lt", "le", "ge") and any(
            isinstance(a, list) or isinstance(a, str) and a.startswith("$")
            for a in args
        ):
            require(
                len(self.units(args[0], b) | self.units(args[1], b)) <= 1,
                "incompatible operand units",
            )
        return calculate(op, *vs)

    def units(self, x, b):
        if isinstance(x, str) and x.startswith("$"):
            v, f = split(x)
            if f in NATIVE:
                c = b[v].get("currency")
                require(c is not None, "currency metadata absent")
                return {c}
            return {"USD-reporting"} if f in REPORTING else set()
        if not isinstance(x, list):
            return set()
        op, *args = x
        if op in (
            "count",
            "argmin",
            "argmax",
            "distinct",
            "every",
            "any",
            "none",
            "and",
            "or",
            "not",
            "missing",
            "eq",
            "ne",
            "gt",
            "ge",
            "lt",
            "le",
            "in",
            "contains",
            "days",
        ):
            return set()
        if op in NESTED | {"first"}:
            rel, var, sub = args[:3]
            src, name = rel.split(".", 1) if "." in rel else ("row", rel)
            result = set()
            for row in self.relation(b[src], name):
                child = {**b, var: row}
                if len(args) == 4 and self.expr(args[3], child) is not True:
                    continue
                result.update(self.units(sub, child))
            return result
        if op == "if":
            args = args[1:]
        return set().union(*(self.units(a, b) for a in args))

    def value(self, expr, row):
        self.pending.clear()
        self.choices = {}
        b = {"row": row}
        first = self.expr(expr, b)
        if not self.pending:
            return first
        variables = sorted(self.pending)
        outcomes = []
        while True:
            options = [self.w.options[x] for x in variables]
            require(all(options), "inconsistent identity evidence")
            require(
                prod(map(len, options)) <= 16384,
                "capability limit: identity alternatives",
            )
            for vals in product(*options):
                self.choices = dict(zip(variables, vals))
                value = self.expr(expr, b)
                if self.pending - set(variables):
                    break
                if outcomes and outcomes[0] != value:
                    return None
                outcomes.append(value)
            if not self.pending - set(variables):
                return outcomes[0]
            variables = sorted(self.pending)
            outcomes = []


def aggregate(plan, items, book, unknown):
    buckets = defaultdict(list)
    if not plan.group_by:
        buckets[()] = []
    for r in items:
        buckets[tuple(r[k] for k in plan.group_by)].append(r)
    result = []
    for key, rs in buckets.items():
        out = dict(zip(plan.group_by, key))
        for k, m in plan.measures.items():
            op = m[0]
            values = [r[m[1]] for r in rs] if len(m) > 1 else []
            if op not in ("count", "distinct"):
                currencies = {r.get("_native", {}).get(m[1]) for r in rs} - {None}
                require(len(currencies) <= 1, "mixed currency calculation")
                if currencies:
                    out.setdefault("_native", {})[k] = next(iter(currencies))
            if op == "sum" and plan.select[m[1]] == "$collateral_usd":
                assets = {}
                for r in rs:
                    for key, amount in r["_assets"]:
                        require(
                            assets.setdefault(key, amount) == amount,
                            "conflicting asset values",
                        )
                v = None if None in values else total("sum", list(assets.values()))
            elif op == "count":
                v = len(rs)
            elif op == "percentile":
                if not values or None in values:
                    v = None
                else:
                    s = sorted(values)
                    i = (len(s) - 1) * m[2]
                    lo = int(i)
                    v = (
                        s[lo]
                        if policy_settings["rules"]["aggregate"]["percentile"]
                        == "lower"
                        else s[lo] + (s[min(lo + 1, len(s) - 1)] - s[lo]) * (i - lo)
                    )
            elif op in ("book_share", "peer_share"):
                require(
                    plan.select[m[1]]
                    == policy_settings["rules"]["aggregate"]["bookField"]
                    and plan.source
                    in policy_settings["rules"]["aggregate"]["shareSources"],
                    "share requires gross",
                )
                denom = (
                    book
                    if op == "book_share"
                    else total("sum", [r[m[1]] for r in items])
                )
                num = total("sum", values)
                v = (
                    None
                    if unknown or not denom or num is None
                    else round(
                        100 * num / denom,
                        policy_settings["rules"]["aggregate"]["precision"],
                    )
                )
            else:
                v = total(op, values)
            out[k] = v
        out["_lineage"] = [r["_ref"] for r in rs]
        result.append(out)
    return result


def finish(plan, items, book, unknown):
    rows = (
        items.result()
        if isinstance(items, Stream)
        else aggregate(plan, items, book, unknown) if plan.measures else items
    )
    for r in rows:
        for k, m in plan.derive.items():
            units = {
                r.get("_native", {}).get(x) for x in m[1:] if isinstance(x, str)
            } - {None}
            require(len(units) <= 1, "incompatible measure units")
            if units:
                r.setdefault("_native", {})[k] = next(iter(units))
            r[k] = calculate(m[0], *[r[x] if isinstance(x, str) else x for x in m[1:]])
    if plan.rank_by:
        col = plan.rank_by.lstrip("-")
        require(
            len({r.get("_native", {}).get(col) for r in rows} - {None}) <= 1,
            "mixed currency rank",
        )
        missing = unknown or any(r[col] is None for r in rows)
        ordered = (
            sorted({r[col] for r in rows}, reverse=plan.rank_by.startswith("-"))
            if not missing
            else []
        )
        ranks = {v: i + 1 for i, v in enumerate(ordered)}
        for r in rows:
            r["rank"] = ranks.get(r[col])
    rows.sort(key=lambda r: canonical(r.get("_ref", r.get("_lineage", []))))
    for k in reversed(plan.order):
        col = k.lstrip("-")
        rows.sort(
            key=lambda r: (
                r[col] is not None if k.startswith("-") else r[col] is None,
                r[col],
            ),
            reverse=k.startswith("-"),
        )
    return rows


def summary_plan(plan: Plan) -> Plan:
    """Canonicalize equivalent restricted projections before policy and cohort checks."""
    if (
        plan.source != "groups"
        or len(plan.select) != 1
        or len(plan.measures) != 1
        or plan.group_by
        or plan.order
        or plan.rank_by
        or plan.derive
        or plan.subjects
        or plan.since
        or plan.known_at
        or plan.membership_at
    ):
        return plan
    label, expr = next(iter(plan.select.items()))
    if expr != "$gross_usd" or next(iter(plan.measures.values())) != ["sum", label]:
        return plan
    q = plan.where
    if q is not True:
        if not (
            isinstance(q, list)
            and len(q) == 3
            and q[0] == "eq"
            and q[1] in ("$country", "$region", "$activity", "$band")
            and type(q[2]) in (int, str)
            and not str(q[2]).startswith("$")
        ):
            return plan
        q = ["eq", q[1], code(q[1][1:], q[2], plan.as_of)]
    return plan.model_copy(
        update={
            "select": {"gross": "$gross_usd"},
            "measures": {"gross": ["sum", "gross"]},
            "where": q,
        }
    )
