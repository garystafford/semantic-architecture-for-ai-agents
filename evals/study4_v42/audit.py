"""Lineage and output integrity are orthogonal to financial correctness."""

import os, json
from pathlib import Path
from collections import defaultdict
import polars as pl
from .contract import digest, dump, Invalid, Halt, filehash, Denied
from .schema import KEYS, SOURCE
from .relations import REFS

FIELDS = {
    "findings": {"key", "status", "amount_usd", "reason"},
    "coverage": {"root_id", "status", "reason"},
    "exclusions": {"key", "reason"},
}
STATES = {"confirmed", "ruled_out", "review", "outside_scope", "unassessed"}


def native_refs(frame):
    refs = frame[REFS]
    if refs.null_count() or frame.height and not refs.list.len().min():
        raise Invalid("missing evidence")
    contributors = defaultdict(set)
    for item in refs.explode(empty_as_null=True).drop_nulls().unique():
        h, seq = item.split("#")
        contributors[h].add(int(seq))
    return contributors


class SubmissionError(Invalid):
    """Only controlled validator guidance may be returned to the analyst."""


def whole_usd(column):
    """Accept integral representations. Never round or rewrite submitted evidence."""
    values = column.drop_nulls()
    if not len(values) or values.dtype.is_integer():
        return
    if values.dtype.is_float():
        if (
            values.is_finite().all()
            and (values.abs() < 2 ** (24 if values.dtype == pl.Float32 else 53)).all()
            and (values == values.floor()).all()
        ):
            return
    if values.dtype.is_decimal() and all(v == int(v) for v in values):
        return
    raise Invalid(
        'amount_usd must be numeric whole USD or null. Check fractional, nonfinite or imprecise values. Use ["round", column] for intended whole-dollar amounts.'
    )


def check(s, kind, f):
    if not FIELDS[kind] <= set(f.columns):
        raise Invalid(
            "missing columns " + ", ".join(sorted(FIELDS[kind] - set(f.columns)))
        )
    key = "root_id" if kind == "coverage" else "key"
    if f.height and any(f[c].dtype != pl.String for c in (key, "reason")):
        raise Invalid(f"{key} and reason must be text")
    if f.height and (
        f[key].null_count()
        or f.filter(pl.col(key).str.strip_chars() == "").height
        or f["reason"].null_count()
        or f.filter(pl.col("reason").str.strip_chars() == "").height
    ):
        raise Invalid(f"{key} and reason cannot be null or blank")
    if "status" in f and (f["status"].null_count() or set(f["status"]) - STATES):
        raise Invalid("invalid disposition")
    if kind == "findings":
        whole_usd(f["amount_usd"])
    if kind == "coverage" and (f.height != 25000 or f[key].n_unique() != 25000):
        raise Invalid(
            "coverage needs 25,000 distinct registered root_id values, one per row"
        )
    if kind != "coverage" and f.height != f.drop(REFS).unique().height:
        from .tools import record

        record(
            s.journal,
            dict(duplicates=kind, count=f.height - f.drop(REFS).unique().height),
        )
    if (
        kind != "coverage"
        and f.drop(REFS).unique()[key].n_unique() != f.drop(REFS).unique().height
    ):
        raise Invalid("conflicting keys")
    refs = native_refs(f)
    definitive = (
        f.filter(pl.col("status").is_in(["confirmed", "ruled_out", "outside_scope"]))
        if "status" in f
        else f.head(0)
    )
    # An exclusion may document a disputed identity. It is not an affirmative
    # decision about that identity. Validate the key and source evidence below.
    # For S2 inspect identity evidence per row in validate(), after
    # distinguishing an asset claim from an attribution to a customer.
    fixed = (
        {}
        if kind == "findings" and getattr(s, "case", None) == "S2"
        else native_refs(definitive)
    )
    seen = set()
    tables = {}
    roots = set()
    source_counts = defaultdict(int)
    for h, idx in refs.items():
        if h not in s.inventory:
            raise Halt("unknown evidence")
        obj = s.inventory[h]
        t = obj["direct"]
        if not obj["complete"] or obj["snapshot"] != s.version or not t:
            raise Invalid("requires complete direct sources")
        if idx and (min(idx) < 0 or max(idx) >= obj["rows"]):
            raise Halt("invalid evidence offset")
        rows = s.load(h)
        tables[h] = (t, rows)
        if t == "identity":
            if (
                h in fixed
                and rows[sorted(fixed[h])].filter(pl.col("status") != "matched").height
            ):
                raise Invalid("blocking identity in definite result")
        else:
            if SOURCE[t] != obj["source"]:
                raise Halt("source substitution")
            if t == "parties":
                roots.update(
                    rows[sorted(idx)].filter(pl.col("is_parent"))["_id"].to_list()
                )
            cols = KEYS[t]
            if not set(cols) <= set(rows.columns):
                raise Halt("missing source keys")
            if t == "fx" and rows[sorted(idx)]["usd_per_10000"].min() <= 0:
                raise Invalid("bad valuation provenance")
        source_counts[obj["source"]] += len(idx)
        seen.add(t)
    if kind == "coverage" and roots != set(f["root_id"]):
        raise Invalid("coverage requires registered parent evidence")
    if (
        kind == "findings"
        and definitive.height
        and definitive["amount_usd"].drop_nulls().len()
        and {"marks", "lines", "accounts", "sureties", "pledges"} & seen
        and "fx" not in seen
    ):
        raise Invalid("amounts require FX evidence")
    from .release import validate

    validate(kind, f, tables, s)
    return dict(sources=dict(source_counts), tables=sorted(seen), rows=f.height)


def submit(s, a):
    if (
        set(a) != {"summary", *FIELDS}
        or not isinstance(a["summary"], str)
        or not a["summary"].strip()
    ):
        raise SubmissionError(
            "Use exactly summary (nonempty text), findings, coverage and exclusions (three handle strings) in the request object."
        )
    outputs = {}
    for k in FIELDS:
        h = a[k]
        if not isinstance(h, str) or not h.strip():
            raise SubmissionError(f"{k} must be a single handle string")
        f = s.load(h)
        try:
            result = check(s, k, f)
        except Invalid as exc:
            raise SubmissionError(f"{k}: {exc}") from None
        outputs[k] = dict(handle=h, sha256=s.inventory[h]["sha256"], **result)
    if s.committed:
        raise Denied()
    item = dict(
        snapshot=s.version,
        summary=a["summary"],
        outputs=outputs,
        journal=filehash(s.journal),
    )
    path = s.path / "submission.json"
    with path.open("x") as file:
        file.write(dump(item))
        file.flush()
        os.fsync(file.fileno())
    s.committed = True
    return {"committed": filehash(path)}


def verify_submission(folder, expected, version):
    folder = Path(folder)
    path = folder / "submission.json"
    if filehash(path) != expected:
        raise Halt("submission changed")
    obj = json.loads(path.read_text())
    if obj["snapshot"] != version or obj["journal"] != filehash(
        folder / "operations.jsonl"
    ):
        raise Halt("evidence drift")
    entries = {
        x["handle"]: x
        for x in map(json.loads, (folder / "operations.jsonl").read_text().splitlines())
        if "handle" in x
    }
    verified = set()

    def visit(h):
        if h in verified:
            return
        entry = entries[h]
        if (
            not entry["complete"]
            or entry["snapshot"] != version
            or filehash(folder / (h + ".parquet")) != entry["sha256"]
        ):
            raise Halt("lost or stale evidence")
        for parent in entry["parents"]:
            visit(parent)
        verified.add(h)

    for o in obj["outputs"].values():
        visit(o["handle"])
        if o["sha256"] != entries[o["handle"]]["sha256"]:
            raise Halt("result replacement")
    return obj
