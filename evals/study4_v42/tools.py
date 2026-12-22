"""Unpaid local tools. Analyst may only use these capability-scoped entry points."""

import json, os, secrets, time
from pathlib import Path
from collections import defaultdict
import polars as pl
from .contract import (
    ARM,
    Analyst,
    Invalid,
    Halt,
    Denied,
    digest,
    dump,
    filehash,
    catalog,
    PRIOR,
    TODAY,
    SHOCK,
)
from .schema import SOURCE, KEYS, FIELDS_ALL, physical
from .queries import compile_read
from .sources import identity
from .documents import search
from .relations import transform, REFS

MAX_ROWS = 40_000_000
MAX_BYTES = 3_000_000_000
TOOLS = {
    "catalog": "List permitted native collections, tables and fields. No arguments.",
    "documents": "Search the analyst business documents with query text. Empty query lists all.",
    "read": "Native request: source plus sql for core/risk (PostgreSQL), lending (MySQL) or trading (ClickHouse). For kyc use source, collection and filter or pipeline (MongoDB). Use full direct rows for evidence. Materializes every result; previews at most 100.",
    "identity": "Get the approved 2025 identity directory including unresolved records and concerns. No arguments.",
    "preview": "Inspect a result set by handle and offset. All operations use complete sets.",
    "batch": "Ordered steps array of {tool,args}; @0, @1 etc refer to result handles by step number. No nested batches.",
    "work": "Generic operations. handles array and op. filter where, derive/select columns object. Expressions are column names, numbers, [literal,string], or prefix arrays with eq ne gt ge lt le and or not + - * / // % null fill if min max text concat abs round in. join two handles on left and right key arrays, how inner/left, _r suffix. union, distinct, sort by, group by array with aggregates {field:[sum/count/n_unique/min/max/first/last/mean/any/all,column]}. closure or cycles with from,to columns and optional starts array returns paths. No internal fields.",
    "evidence": "Inspect contributing native identifiers for one row. Specify handle, row (zero-based), and optional offset. Returns up to 100 source keys and record handles.",
    "submit": 'Request object must have exactly four fields: summary (nonempty text), findings, coverage, exclusions (each a single handle string, never nested). amount_usd must be finite numeric whole USD or null if unknown. A whole-valued float is valid. The work expression ["round", column] rounds to whole units. Use a native identifier as key or join identifiers with |, including any wave or role. Include root_id and the parent record for group findings and all year-end practice amounts and amount_kind for amounts (gross, net, excess, headroom, call, protection, share, limit or component). Provide as_of for dated amounts and prior_as_of for comparisons. Findings columns key,status,amount_usd,reason plus required question fields, authority and business IDs. Coverage columns root_id,status,reason for every registered root. Exclusions key,reason. Status confirmed, ruled_out, review, outside_scope or unassessed. Evidence follows selected rows automatically. Each coverage row needs evidence of its own registered parent. Exclusions may document disputed identities. For firm amounts include matching dated currency records where applicable. You can correct a rejected submission. One accepted submission ends the session.',
}


def specs(arm):
    if arm not in tuple(ARM):
        raise Denied()
    tools = TOOLS.copy()
    if arm in ("B", "E"):
        tools["ontology"] = (
            "Inspect the dated ontology, proof handles and business mappings. Supply date. Direct native facts already read are inferred together."
        )
    if arm == "E":
        tools["measure"] = (
            "Empty arguments list approved metrics. Specify name and date. For calls/protection/net also supply handle with catalog inputs. Other measures perform live native reads. One grain per metric. No aggregation across dates."
        )
    return [
        dict(
            type="function",
            name=k,
            description=v,
            strict=True,
            parameters={
                "type": "object",
                "properties": {
                    "request": {
                        "type": "string",
                        "description": "JSON object serialized as text",
                    }
                },
                "required": ["request"],
                "additionalProperties": False,
            },
        )
        for k, v in tools.items()
    ]


def record(path, event):
    with path.open("a") as out:
        out.write(dump(event) + "\n")
        out.flush()
        os.fsync(out.fileno())


def readframe(rows):
    batches = []
    batch = []
    for r in rows:
        batch.append(r)
        if len(batch) == 20000:
            batches.append(pl.from_dicts(batch, infer_schema_length=None))
            batch = []
    if batch:
        batches.append(pl.from_dicts(batch, infer_schema_length=None))
    if not batches:
        return pl.DataFrame()
    return pl.concat(batches, how="diagonal_relaxed").with_columns(
        pl.selectors.temporal().cast(pl.String)
    )


class Session:
    def __init__(self, arm, native, path, version):
        self.allowed = {s["name"] for s in specs(arm)}
        self.arm = arm
        self.native = native
        self.path = Path(path)
        self.path.mkdir(mode=0o700, parents=True, exist_ok=False)
        self.journal = self.path / "operations.jsonl"
        self.inventory = {}
        self.used = 0
        self.count = 0
        self.sources = defaultdict(list)
        self.start = time.monotonic()
        self.version = version
        self.committed = False
        self.derived = {}
        self.exceptions = {}

    def load(self, h):
        if h not in self.inventory:
            raise Denied("unknown or cross-session handle")
        path = self.path / (h + ".parquet")
        if (
            not self.inventory[h]["complete"]
            or self.inventory[h]["snapshot"] != self.version
            or not path.is_file()
            or filehash(path) != self.inventory[h]["sha256"]
        ):
            raise Halt("result digest mismatch")
        return pl.read_parquet(path)

    def put(self, f, op, parents=(), direct=None, source=None):
        if self.used + f.estimated_size() > MAX_BYTES:
            raise Invalid("temporary storage limit")
        h = secrets.token_hex(10)
        if source:
            if any(x.startswith("__") for x in f.columns):
                raise Denied()
            if direct and f.height:
                keys = (
                    KEYS[direct]
                    if direct != "identity"
                    else ("directory", "local_id", "kyc", "status")
                )
                if not set(keys) <= set(f.columns):
                    direct = None
                elif f.select(keys).is_duplicated().any():
                    raise Halt("duplicate source keys")
            f = (
                f.with_row_index("__offset")
                .with_columns(
                    pl.concat_list(
                        pl.concat_str(
                            pl.lit(h + "#"), pl.col("__offset").cast(pl.String)
                        )
                    ).alias(REFS)
                )
                .drop("__offset")
            )
        if REFS not in f.columns:
            raise Halt("lost lineage")
        path = self.path / (h + ".parquet")
        f.write_parquet(path, compression="zstd")
        self.used += path.stat().st_size
        entry = dict(
            handle=h,
            operation=op,
            parents=parents,
            source=source,
            direct=direct,
            rows=f.height,
            bytes=path.stat().st_size,
            complete=True,
            sha256=filehash(path),
            snapshot=self.version,
            elapsed=time.monotonic() - self.start,
        )
        self.inventory[h] = entry
        if (
            direct
            and direct != "identity"
            and set(FIELDS_ALL[direct]) <= set(f.columns)
        ):
            self.sources[direct].append(h)
        record(self.journal, entry)
        return h

    def preview(self, h, offset=0, n=100):
        if h not in self.inventory:
            raise Denied()
        if type(offset) != int or offset < 0:
            raise Invalid("invalid offset")
        f = self.load(h).slice(offset, n)
        return dict(
            handle=h,
            rows=self.inventory[h]["rows"],
            offset=offset,
            preview=f.drop(REFS).to_dicts(),
        )

    def evidence(self, h, row, offset=0):
        if type(row) != int or type(offset) != int or row < 0 or offset < 0:
            raise Invalid("invalid index")
        refs = self.load(h)[REFS][row].to_list()
        sources = {}
        items = []
        for item in refs[offset : offset + 100]:
            origin, seq = item.split("#")
            entry = self.inventory[origin]
            table = entry["direct"]
            if not table:
                raise Invalid("not direct evidence")
            if origin not in sources:
                sources[origin] = self.load(origin)
            keys = (
                KEYS[table]
                if table != "identity"
                else ("directory", "local_id", "kyc", "status")
            )
            fields = sources[origin].select(keys).row(int(seq), named=True)
            items.append(
                dict(
                    handle=origin,
                    offset=int(seq),
                    source=entry["source"],
                    table=physical(table) if table != "identity" else table,
                    keys=fields,
                )
            )
        return dict(count=len(refs), offset=offset, items=items)

    def fetch(self, q, hidden=False):
        plan = compile_read(Analyst(), q)
        self.count += 1
        if self.count > 512:
            raise Invalid("statement limit")
        start = time.monotonic()
        f = readframe(self.native.read(plan))
        elapsed = time.monotonic() - start
        if elapsed > 30:
            raise Invalid("native time limit")
        t = plan.direct
        if t and not f.width:
            f = pl.DataFrame({k: [] for k in FIELDS_ALL[t]})
        if t and not set(KEYS[t]) <= set(f.columns):
            t = None
        if plan.source == "kyc" and "projection" in q:
            t = None
        if f.height > MAX_ROWS:
            raise Invalid("native row limit")
        h = self.put(
            f,
            dict(
                native=plan.statement,
                seconds=elapsed,
                metric_read=hidden,
                tables=plan.tables,
            ),
            direct=t,
            source=plan.source,
        )
        return h

    def raw(self, t, date):
        if t == "identity":
            return self.put(
                readframe(identity()),
                {"identity": "phase11-v1:3"},
                source="identity",
                direct=t,
            )
        s = SOURCE[t]
        if s == "kyc":
            q = dict(source=s, collection=physical(t), filter={})
        else:
            predicate = f" WHERE mark_date='{date}'" if t == "marks" else ""
            q = dict(source=s, sql=f"SELECT * FROM {physical(t)}{predicate}")
        h = self.fetch(q, True)
        if t == "marks":
            # All trades in this snapshot have marks at both closes.
            check = self.fetch(
                dict(
                    source="trading",
                    sql="SELECT count(DISTINCT trade_id) AS population FROM "
                    + physical(t),
                ),
                True,
            )
            if self.load(check)["population"][0] != self.load(h)["trade_id"].n_unique():
                raise Halt("missing dated trade valuation")
        return h

    def reason(self, day):
        from .ontology import infer, MAPPINGS

        frames = {}
        parents = []
        for table in MAPPINGS:
            if not self.sources[table]:
                continue
            hs = self.sources[table]
            parents.extend(hs)
            frames[table] = pl.concat(
                [self.load(h) for h in hs], how="diagonal_relaxed"
            ).unique(subset=list(KEYS[table]))
        token = (day, tuple(parents))
        if token not in self.derived:
            self.derived[token] = {
                k: self.put(frame, dict(proof=k, date=day), parents)
                for k, frame in infer(frames, day).items()
            }
        return self.derived[token]

    def owners(self, parties, proof):
        from .measures import join

        roots = parties.filter(pl.col("is_parent")).select(
            pl.col("_id").alias("group"), REFS
        )
        paths = proof.select(
            pl.col("origin").alias("group"), pl.col("target").alias("kyc"), REFS
        )
        mapped = join(paths, roots, "group", "inner")
        return pl.concat(
            [mapped, roots.with_columns(pl.col("group").alias("kyc"))],
            how="diagonal_relaxed",
        )

    def metric(self, a):
        from . import measures as m

        if not a:
            return m.glossary()
        name = a["name"]
        day = a["date"]
        if name not in m.META or day not in m.glossary()[name]["dates"]:
            raise Invalid("metric/date")
        if name in ("calls", "net", "protection"):
            if set(a) != {"name", "handle", "date"}:
                raise Invalid("metric arguments")
            handles = [a["handle"]]
            f = self.load(handles[0])
            if name == "net":
                if "as_of" in f and f.filter(pl.col("as_of") != day).height:
                    raise Invalid("net date")
                result = m.net(f)
            else:
                cols = ["lines", "accounts", "identity", "fx"]
                cols += (
                    ["support", "parties", "ownership"]
                    if "contract_id" in f
                    else ["liens", "pledges", "security", "marks"]
                )
                tables = {}
                for t in cols:
                    h = self.raw(t, TODAY)
                    handles.append(h)
                    tables[t] = self.load(h)
                if "contract_id" in f:
                    h = self.reason(day)["controls"]
                    handles.append(h)
                    tables["groups"] = self.owners(tables["parties"], self.load(h))
                result = m.protection(f, tables, day, name == "calls")
        else:
            if set(a) != {"name", "date"}:
                raise Invalid("unsupported dimension")
            tables = m.META[name][3].split(",")[0].split()
            if name in ("gross", "facilities") and day == PRIOR:
                tables += ["terms", "history"]
            if name == "share":
                tables += ["parties"]
            handles = [self.raw(t, day) for t in tables]
            frames = {t: self.load(h) for t, h in zip(tables, handles)}
            if name == "share":
                controls = []
                for dt in frames["flows"]["event_date"].unique():
                    proof = self.reason(dt)["controls"]
                    handles.append(proof)
                    links = self.load(proof)
                    roots = (
                        frames["parties"]
                        .filter(pl.col("is_parent"))
                        .select(pl.col("_id").alias("group"), REFS)
                    )
                    paths = links.select(
                        pl.col("origin").alias("group"),
                        pl.col("target").alias("kyc"),
                        REFS,
                    )
                    mapped = m.join(paths, roots, "group", "inner")
                    controls.append(
                        pl.concat(
                            [mapped, roots.with_columns(pl.col("group").alias("kyc"))],
                            how="diagonal_relaxed",
                        ).with_columns(pl.lit(dt).alias("event_date"))
                    )
                result = m.shares(frames, pl.concat(controls))
            else:
                result = {
                    "limits": m.effective,
                    "facilities": m.facilities,
                    "gross": m.gross,
                }[name](frames, day)
        return self.put(
            result.with_columns(pl.lit(day).alias("as_of")),
            dict(measure=name, version="42.1", date=day),
            handles,
        )

    def call(self, tool, a, small=False):
        if self.committed or tool not in self.allowed:
            raise Denied("unauthorized capability")
        if tool == "catalog":
            return catalog()
        if tool == "documents":
            return search(a.get("query", ""))
        if tool == "evidence":
            return self.evidence(a["handle"], a["row"], a.get("offset", 0))
        if tool == "preview":
            return self.preview(a["handle"], a.get("offset", 0))
        if tool == "batch":
            results = []

            def sub(x):
                if isinstance(x, str) and x.startswith("@") and x[1:].isdigit():
                    return results[int(x[1:])]["handle"]
                if isinstance(x, list):
                    return [sub(y) for y in x]
                if isinstance(x, dict):
                    return {k: sub(v) for k, v in x.items()}
                return x

            if small or len(a["steps"]) > 64:
                raise Invalid("batch limit")
            for step in a["steps"]:
                if step["tool"] in ("batch", "submit"):
                    raise Invalid("invalid batch operation")
                results.append(self.call(step["tool"], sub(step["args"]), True))
            return results
        if tool == "ontology":
            from .ontology import MAPPINGS, schema

            day = a["date"]
            from datetime import date

            if not (PRIOR <= date.fromisoformat(day).isoformat() <= SHOCK):
                raise Invalid("reporting date")
            return dict(mappings=MAPPINGS, chains=schema(), proofs=self.reason(day))
        if tool == "measure":
            h = self.metric(a)
            if isinstance(h, dict):
                return h
        elif tool == "work":
            handles = a["handles"]
            h = self.put(transform([self.load(x) for x in handles], a), a, handles)
        elif tool == "identity":
            h = self.raw("identity", TODAY)
        elif tool == "read":
            h = self.fetch(a)
        elif tool == "submit":
            from .audit import submit

            return submit(self, a)
        else:
            raise Denied()
        result = self.preview(h, 0, 2 if small else 100)
        if (
            tool == "read"
            and self.arm in ("B", "E")
            and self.inventory[h]["direct"]
            in (
                "ownership",
                "lines",
                "support",
                "security",
                "liens",
                "commercial",
                "flows",
            )
        ):
            result["proofs"] = self.reason(TODAY)
        return result
