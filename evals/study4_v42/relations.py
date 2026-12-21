"""Request-scoped relations. Expressions have no file, process or database access."""

from collections import deque
import polars as pl
import networkx as nx
import re
from .contract import Invalid, Denied

REFS = "__lineage"


def field(k):
    if not isinstance(k, str) or not re.fullmatch("[A-Za-z][A-Za-z0-9_]*|_id", k):
        raise Invalid("invalid field")
    return k


def expr(v):
    if isinstance(v, str):
        return pl.col(field(v))
    if v is None or type(v) in (float, int, bool):
        return pl.lit(v)
    if not isinstance(v, list) or not v:
        raise Invalid("expression required")
    op, *a = v
    if op == "literal" and len(a) == 1 and isinstance(a[0], str):
        return pl.lit(a[0])
    if op == "in" and len(a) == 2 and isinstance(a[1], list):
        return expr(a[0]).is_in(a[1])
    ops = {
        "eq": lambda x, y: x == y,
        "ne": lambda x, y: x != y,
        "gt": lambda x, y: x > y,
        "ge": lambda x, y: x >= y,
        "lt": lambda x, y: x < y,
        "le": lambda x, y: x <= y,
        "and": lambda x, y: x & y,
        "or": lambda x, y: x | y,
        "not": lambda x: ~x,
        "+": lambda x, y: x + y,
        "-": lambda x, y: x - y,
        "*": lambda x, y: x * y,
        "/": lambda x, y: x / y,
        "//": lambda x, y: x // y,
        "%": lambda x, y: x % y,
        "null": lambda x: x.is_null(),
        "fill": lambda x, y: x.fill_null(y),
        "if": lambda t, x, y: pl.when(t).then(x).otherwise(y),
        "min": pl.min_horizontal,
        "max": pl.max_horizontal,
        "text": lambda x: x.cast(pl.String),
        "concat": lambda *xs: pl.concat_str(list(xs)),
        "abs": lambda x: x.abs(),
        "round": lambda x: x.round(0),
    }
    if op not in ops:
        raise Invalid("unknown expression")
    return ops[op](*(expr(x) for x in a))


def transform(inputs, s):
    left = inputs[0]
    op = s["op"]
    if op == "filter":
        return left.filter(expr(s["where"]))
    if op in ("select", "derive"):
        es = [expr(v).alias(field(k)) for k, v in s["columns"].items()]
        return left.select(*es, REFS) if op == "select" else left.with_columns(*es)
    if op == "union":
        return pl.concat(inputs, how="diagonal_relaxed")
    if op == "sort":
        return left.sort([field(x) for x in s["by"]])
    if op == "join":
        how = s.get("how", "inner")
        if how not in ("left", "inner"):
            raise Invalid("join type")
        right = inputs[1].rename({REFS: "__right"})
        return (
            left.join(
                right,
                left_on=[field(x) for x in s["left"]],
                right_on=[field(x) for x in s["right"]],
                how=how,
                suffix="_r",
            )
            .with_columns(
                pl.concat_list(
                    pl.col(REFS),
                    pl.col("__right").fill_null(pl.lit([], dtype=pl.List(pl.String))),
                ).alias(REFS)
            )
            .drop("__right")
        )
    if op in ("group", "distinct"):
        keys = (
            [field(x) for x in s["by"]]
            if op == "group"
            else [field(x) for x in left.columns if x != REFS]
        )
        aggs = []
        for k, (fn, col) in s.get("aggregates", {}).items():
            if fn not in (
                "sum",
                "count",
                "n_unique",
                "first",
                "last",
                "min",
                "max",
                "mean",
                "all",
                "any",
            ):
                raise Invalid("aggregate")
            aggs.append(getattr(expr(col), fn)().alias(field(k)))
        method = (
            left.group_by(keys, maintain_order=True)
            if keys
            else left.with_columns(pl.lit(1).alias("__all")).group_by("__all")
        )
        res = method.agg(
            *aggs,
            pl.col(REFS).explode(empty_as_null=True).drop_nulls().unique().alias(REFS),
        )
        return res if keys else res.drop("__all")
    if op in ("closure", "cycles"):
        return graph(left, field(s["from"]), field(s["to"]), op, s.get("starts"))
    raise Invalid("unknown transform")


def graph(frame, src, dst, op, starts=None):
    g = nx.DiGraph()
    for a, b, refs in frame.select(src, dst, REFS).iter_rows():
        if a is None or b is None:
            raise Invalid("unresolved endpoint")
        if not g.has_edge(a, b):
            g.add_edge(a, b, refs=[])
        g[a][b]["refs"].extend(refs)
    schema = {
        "origin": pl.String,
        "target": pl.String,
        "path": pl.List(pl.String),
        REFS: pl.List(pl.String),
    }
    out = []
    if op == "cycles":
        comp = {
            k: i for i, c in enumerate(nx.strongly_connected_components(g)) for k in c
        }
        pairs = (
            (a, b, [a] + nx.shortest_path(g, b, a))
            for a, b in g.edges
            if comp[a] == comp[b]
        )
    else:
        pairs = (
            (a, b, path)
            for a in (starts if starts is not None else g.nodes)
            if a in g
            for b, path in nx.single_source_shortest_path(g, a).items()
            if a != b
        )
    for a, b, path in pairs:
        if len(out) >= 2000000:
            raise Invalid("traversal result limit")
        out.append(
            (a, b, path, [r for x, y in zip(path, path[1:]) for r in g[x][y]["refs"]])
        )
    return pl.DataFrame(out, schema=schema, orient="row")
