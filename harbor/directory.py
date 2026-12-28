"""Index publication lives beside the private base directory and outside the analyst."""

import json
import sqlite3
from contextlib import closing

from .contract import canonical, require
from .graph import edge_context
from .operational import location, revisions


def match_notice(name, notice):
    v = notice["values"]
    key = ":".join(
        [
            v["directory"],
            notice["target"],
            notice["effective"],
            notice["end"],
            notice["recorded"],
        ]
    )
    uri = edge_context(
        name, {"edge": "identity." + notice["event"], "recorded": notice["recorded"]}
    )
    return uri, key, v["party"]


def stage(folder, name, source, rows, generation, graph):
    # One SQLite transaction binds the projected records to a specific physical graph.
    with closing(sqlite3.connect(folder / "active.sqlite", timeout=10)) as c, c:
        c.execute(
            "create table if not exists heads(name,source,generation,graph,pos,primary key(name,source))"
        )
        c.execute(
            "create table if not exists changes(name,source,pos,notice,primary key(name,source,pos))"
        )
        for row in rows:
            values = (name, source, row["pos"], canonical(row))
            c.execute("insert or ignore into changes values(?,?,?,?)", values)
            require(
                c.execute(
                    "select notice from changes where name=? and source=? and pos=?",
                    values[:3],
                ).fetchone()
                == (values[3],),
                "different directory revision",
            )
        c.execute(
            "insert or replace into heads values(?,?,?,?,?)",
            (name, source, generation, graph, len(rows)),
        )


def read_index(name, source, generation, graph, needed):
    path = location("control") / "active.sqlite"
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as c:
        head = c.execute(
            "select generation,graph,pos from heads where name=? and source=?",
            (name, source),
        ).fetchone()
        require(
            head and head[:2] == (generation, graph) and head[2] >= needed,
            "pending relationship publication",
        )
        return [
            json.loads(r[0])
            for r in c.execute(
                "select notice from changes where name=? and source=? and pos<=? order by pos",
                (name, source, needed),
            )
        ]


def modify_index(db, snap):
    # A private, disk-backed copy only for changed directories. Published snapshots
    # and the immutable base remain available to other historical readers.
    delta = [
        e
        for e in snap["events"]
        if e["change"] in ("rename", "register", "identity") or e["change"] == "batch"
    ]
    if not delta:
        return db
    ix = sqlite3.connect("")
    try:
        db.backup(ix)
        for row in revisions(delta):
            v = row["values"]
            key = row["target"]
            rec = row["recorded"]
            start, end = row["effective"], row["end"]
            if row["change"] == "identity":
                state = "matched" if v["party"] else "withdrawn"
                ix.execute(
                    "insert into decisions values (?,?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        v["directory"],
                        key,
                        state,
                        v["party"],
                        "authorized source revision",
                        "[]",
                        canonical(v["candidates"]),
                        1,
                        row["packet"],
                        start,
                        end,
                        rec,
                    ),
                )
            if not start <= snap["day"] <= end:
                continue
            records = []
            if row["change"] == "register":
                records = [("parties", key, v["legal_name"], v["registration"])]
            if row["change"] == "rename":
                ix.execute(
                    "update directory set label=?,search=?||' '||search where id=? and kind='parties'",
                    (v["legal_name"], v["legal_name"].casefold(), key),
                )
            if row["change"] == "batch":
                from .contract import DIRS, FIELDS

                for item in v["records"]:
                    t = item["table"]
                    if t not in {
                        *DIRS.values(),
                        "accounts",
                        "lines",
                        "sureties",
                        "trades",
                        "pledges",
                    }:
                        continue
                    k = item["row"][FIELDS[t][0]]
                    label = item["row"][FIELDS[t][1]] if t in DIRS.values() else k
                    records.append((t, k, label, ""))
            for t, k, label, extra in records:
                ix.execute("delete from directory where kind=? and id=?", (t, k))
                ix.execute(
                    "insert into directory values(?,?,?,?,?,?,?,?)",
                    (
                        t,
                        k,
                        label,
                        f"{label} {k} {extra}".casefold(),
                        row["packet"],
                        start,
                        end,
                        rec,
                    ),
                )
        ix.commit()
        return ix
    except Exception:
        ix.close()
        raise
    finally:
        db.close()
