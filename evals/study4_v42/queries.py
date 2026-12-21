"""Compile a single native read. Derived output is never trusted as a direct fact."""

import re
from dataclasses import dataclass

from sqlglot import errors, exp, parse

from .contract import DIALECT, Denied, Invalid
from .schema import TABLES, SOURCE, FIELDS_ALL

FUNCTIONS = {
    "ABS",
    "AVG",
    "COUNT",
    "MAX",
    "MIN",
    "SUM",
    "COUNT_IF",
    "COUNTIF",
    "IFNULL",
    "COALESCE",
    "NULLIF",
    "IF",
    "CASE",
    "CAST",
    "TRY_CAST",
    "ROUND",
    "FLOOR",
    "CEIL",
    "CEILING",
    "POWER",
    "SQRT",
    "MOD",
    "GREATEST",
    "LEAST",
    "LOWER",
    "UPPER",
    "LENGTH",
    "CHAR_LENGTH",
    "TRIM",
    "REPLACE",
    "SUBSTRING",
    "SUBSTR",
    "CONCAT",
    "CONCAT_WS",
    "LEFT",
    "RIGHT",
    "STR_POSITION",
    "DATE",
    "DATE_TRUNC",
    "DATE_DIFF",
    "DATE_ADD",
    "DATE_SUB",
    "YEAR",
    "MONTH",
    "DAY",
    "EXTRACT",
    "TO_DATE",
    "TODATE",
    "TOYEAR",
    "TOMONTH",
    "TOSTRING",
    "TOINT64",
    "ROW_NUMBER",
    "RANK",
    "DENSE_RANK",
    "LAG",
    "LEAD",
    "FIRST_VALUE",
    "LAST_VALUE",
    "ARRAY_AGG",
    "STRING_AGG",
    "GROUP_CONCAT",
    "ARGMAX",
    "ARGMIN",
    "SUMIF",
    "UNIQEXACT",
    "REGEXP_LIKE",
    "REGEXP_REPLACE",
    "CURRENT_DATE",
    "AND",
    "OR",
    "EXISTS",
}
STAGES = {
    "$match",
    "$group",
    "$sort",
    "$limit",
    "$skip",
    "$project",
    "$count",
    "$unwind",
    "$addFields",
    "$set",
    "$unset",
    "$sortByCount",
    "$lookup",
    "$graphLookup",
    "$replaceRoot",
    "$replaceWith",
    "$facet",
}


@dataclass
class Plan:
    source: str
    tables: list
    statement: object
    direct: str | None = None


def table(role, s, name):
    if not isinstance(name, str) or name not in TABLES:
        raise Denied()
    t = TABLES[name]
    role.table(t)
    if SOURCE[t] != s:
        raise Denied()
    return t


def mongo(role, q):
    name = q["collection"]
    t = table(role, "kyc", name)
    tables = {t}

    def check(v):
        if isinstance(v, dict):
            for k, x in v.items():
                if k in (
                    "$function",
                    "$accumulator",
                    "$where",
                    "$out",
                    "$merge",
                    "$unionWith",
                    "$documents",
                    "$search",
                    "$currentOp",
                    "$changeStream",
                    "$collStats",
                    "$indexStats",
                    "$listSessions",
                    "$listLocalSessions",
                    "$planCacheStats",
                ):
                    raise Denied()
                if k in ("$lookup", "$graphLookup"):
                    tables.add(table(role, "kyc", x["from"]))
                    if "pipeline" in x:
                        stages(x["pipeline"])
                if k == "$facet":
                    for p in x.values():
                        stages(p)
                check(x)
        if isinstance(v, list):
            for x in v:
                check(x)

    def stages(pipeline):
        if not isinstance(pipeline, list):
            raise Invalid("pipeline array required")
        for stage in pipeline:
            if (
                not isinstance(stage, dict)
                or len(stage) != 1
                or next(iter(stage)) not in STAGES
            ):
                raise Denied()

    direct = t
    if "pipeline" in q:
        if set(q) != {"source", "collection", "pipeline"}:
            raise Invalid("unexpected pipeline arguments")
        stages(q["pipeline"])
        if any(
            next(iter(x)) not in ("$match", "$sort", "$skip", "$limit")
            for x in q["pipeline"]
        ):
            direct = None
    elif set(q) - {
        "source",
        "collection",
        "filter",
        "sort",
        "limit",
        "skip",
        "projection",
    } or not isinstance(q.get("filter", {}), dict):
        raise Invalid("invalid find")
    elif any(
        type(v) not in (int, bool) or v not in (0, 1)
        for v in q.get("projection", {}).values()
    ):
        direct = None
    check(q)
    if not role.indirect and "ownership" in tables and direct is None:
        raise Denied()
    return Plan("kyc", sorted(tables), q, direct)


def compile_read(role, q):
    s = q["source"]
    if s not in role.sources:
        raise Denied()
    if s == "kyc":
        return mongo(role, q)
    if set(q) != {"source", "sql"}:
        raise Invalid("source and sql required")
    dialect = DIALECT[s]
    sql = q["sql"]
    if not isinstance(sql, str) or re.search(
        r"(/\*|--|#|\\|@|\x00|\b(?:OUTFILE|DUMPFILE|SETTINGS|FORMAT|INTO|LOCK)\b)",
        sql,
        re.IGNORECASE,
    ):
        raise Denied()
    try:
        trees = parse(sql, read=dialect, error_level=errors.ErrorLevel.RAISE)
    except errors.SqlglotError as exc:
        raise Invalid("invalid SQL syntax") from exc
    if len(trees) != 1 or not isinstance(trees[0], (exp.Select, exp.SetOperation)):
        raise Denied()
    tree = trees[0]
    from sqlglot.optimizer.scope import Scope, traverse_scope

    # Resolve CTE names where they are actually visible.
    virtual = set()
    for scope in traverse_scope(tree):
        for tab in scope.tables:
            if isinstance(scope.sources.get(tab.alias_or_name), Scope):
                virtual.add(id(tab))
    ctes = {c.alias for c in tree.find_all(exp.CTE)}
    physical = []
    for n in tree.walk():
        if isinstance(
            n,
            (
                exp.DDL,
                exp.DML,
                exp.Command,
                exp.Lock,
                exp.Into,
                exp.Parameter,
                exp.Dot,
                exp.Placeholder,
                exp.Hint,
            ),
        ):
            raise Denied()
        if isinstance(n, exp.Identifier) and not re.fullmatch(
            r"[A-Za-z_][A-Za-z0-9_]*", n.name
        ):
            raise Denied()
        if (
            isinstance(n, exp.Func)
            and (n.name.upper() if isinstance(n, exp.Anonymous) else n.sql_name())
            not in FUNCTIONS
        ):
            raise Denied()
        if isinstance(n, exp.Table):
            if n.db or n.catalog or not isinstance(n.this, exp.Identifier):
                raise Denied()
            if id(n) not in virtual:
                physical.append(table(role, s, n.name))
    if not physical:
        raise Denied()
    if any(
        col.name.lower()
        in {
            "ctid",
            "xmin",
            "xmax",
            "tableoid",
            "cmin",
            "cmax",
            "_part",
            "_partition_id",
            "_path",
            "_file",
        }
        for col in tree.find_all(exp.Column)
    ):
        raise Denied()
    direct = None
    if (
        len(physical) == 1
        and isinstance(tree, exp.Select)
        and not ctes
        and len(list(tree.find_all(exp.Select))) == 1
        and not tree.args.get("joins")
    ):
        t = physical[0]
        if all(
            (type(c) is exp.Star and not any(c.args.values()))
            or (type(c) is exp.Column and c.name in FIELDS_ALL[t])
            for c in tree.expressions
        ):
            direct = t
    try:
        compiled = tree.sql(
            dialect=dialect, unsupported_level=errors.ErrorLevel.RAISE, comments=False
        )
    except errors.SqlglotError as exc:
        raise Invalid("cannot safely render native SQL") from exc
    return Plan(s, sorted(set(physical)), compiled, direct)
