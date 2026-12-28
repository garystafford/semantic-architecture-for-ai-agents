"""Verify native releases under limited readers. No answer data in publication."""

import gzip
import itertools
import json
import os
import sqlite3
import sys
from collections import Counter, defaultdict
from contextlib import closing

import rdflib

from esi.enterprise.resolve import Resolver
from esi.integrity import sha
from harbor import credit_catalog as credit
from harbor.contract import (
    DIRS,
    EDITIONS,
    FIELDS,
    KEYS,
    MONTHS,
    OPEN,
    REGISTERS,
    SOURCE,
    START,
    canonical,
    dateplus,
    digest,
    reference,
    require,
    status,
)
from harbor.edition import RESTRICTED
from harbor.graph import E, H, direct, graphname
from harbor.native import Reader, root
from scripts.load_sources import private
from scripts.source_proof import Proof


def counts(reader):
    sources = SOURCE | credit.SOURCE if reader.manifest.get("credit") else SOURCE
    for t, s in sources.items():
        name = reader.prefix + t
        q = f"SELECT count(*) FROM {name}"
        if s == "kyc":
            count = reader.kyc[name].count_documents({})
        elif s == "trading":
            count = reader.trades.query(q).first_row[0]
        else:
            with reader.sql[s].cursor() as c:
                c.execute(q)
                count = c.fetchone()[0]
        require(count == reader.manifest["counts"][t], t + " universe")


class ReplayedPacket(ValueError):
    """The raw packet is withheld. Its replay adds no second financial fact."""

    def __init__(self, receipt):
        self.receipt = receipt
        super().__init__("duplicate " + receipt["table"] + " (idempotent replay)")


def posting_receipt(rows, original):
    """Check a replay against the independently issued inventory before acknowledging it."""
    from harbor.native import fingerprint

    unique = {}
    duplicates = []
    for row in rows:
        key = tuple(row[f] for f in KEYS["postings"])
        if key in unique:
            require(
                canonical(row) == canonical(unique[key]),
                "conflicting duplicate postings",
            )
            duplicates.append({"key_digest": digest(key), "row_digest": digest(row)})
        else:
            unique[key] = row
    normalized = list(unique.values())
    received = fingerprint(
        [tuple(r[f] for f in FIELDS["postings"]) for r in normalized]
    )
    require(
        canonical(received) == canonical(original),
        "replayed postings differ from issued inventory",
    )
    require(duplicates, "no replay")
    return normalized, {
        "table": "postings",
        "disposition": "idempotent replay",
        "raw_rows": len(rows),
        "unique_rows": len(unique),
        "issued_inventory": original,
        "duplicates": sorted(duplicates, key=canonical),
        "additional_contributions": 0,
        "packet_digest": digest(sorted(rows, key=canonical)),
    }


def verify(data, gaps=(), *, issued=None):
    declared = set(map(tuple, gaps))
    for t in FIELDS:
        require(t in data and data[t] is not None, "missing source packet: " + t)
    for t, rows in data.items():
        if len(rows) == len({tuple(r[k] for k in KEYS[t]) for r in rows}):
            continue
        if t == "postings" and issued is not None:
            normalized, receipt = posting_receipt(rows, issued[t])
            verify({**data, t: normalized}, gaps)
            raise ReplayedPacket(receipt)
        raise ValueError("duplicate " + t)
    # Resolve issued revisions without changing the source rows. Verify each
    # original statement against the events known when it was recorded.
    for table, fields in [
        ("postings", ("account", "seq")),
        ("statements", ("account", "close_day")),
    ]:
        unique = {(r[fields[0]], r[fields[1]]) for r in data[table]}
        if len(unique) != len(data[table]):
            by_account = defaultdict(list)
            for r in data["postings"]:
                by_account[r["account"]].append(r)
            opening = {r["account"]: r["opening"] for r in data["accounts"]}
            for statement in data["statements"]:
                account = statement["account"]
                observed = {}
                for r in sorted(by_account[account], key=lambda v: v["recorded"]):
                    if (
                        r["booked"][:10] <= statement["close_day"]
                        and r["recorded"] <= statement["recorded"]
                    ):
                        observed[r["seq"]] = r["delta"]
                require(
                    len(observed) == statement["entries"]
                    and opening[account] + sum(observed.values())
                    == statement["balance"],
                    "prior statement conflict",
                )
            latest = {}
            for series, cols in [
                ("postings", ("account", "seq")),
                ("statements", ("account", "close_day")),
            ]:
                latest[series] = {}
                for r in sorted(data[series], key=lambda v: v["recorded"]):
                    latest[series][tuple(r[c] for c in cols)] = r
            projected = {
                **data,
                **{t: list(rows.values()) for t, rows in latest.items()},
            }
            return verify(projected, gaps)
    ids = {t: {r[FIELDS[t][0]] for r in data[t]} for t in DIRS.values()}
    for t, reg, local, owner, amount in [
        ("accounts", "account", "customers", "cif", "opening"),
        ("lines", "facility", "borrowers", "borrower_id", "committed"),
        ("sureties", "guarantee", "borrowers", "obligor", "face"),
        ("trades", "trade", "counterparties", "cp_id", ""),
    ]:
        issued = {r["instrument"]: r for r in data[reg + "_register"]}
        require(set(issued) == {r[reg] for r in data[t]}, "missing contract " + t)
        for r in data[t]:
            i = issued[r[reg]]
            require(
                i["local"] in ids[local]
                and r[owner] == i["local"]
                and r["currency"] == i["currency"]
                and r.get("bridge", "") == i["bridge"],
                "contract conflict",
            )
            require(
                i["start"] <= i["end"]
                and (not i["early"] or i["start"] <= i["early"] <= i["end"])
                and i["end"]
                == r.get("maturity", r.get("closed", r.get("expires", i["end"]))),
                "contract time",
            )
    lines = {r["bridge"]: r for r in data["lines"]}
    require(len(lines) == len(data["lines"]), "bridge conflict")
    accounts = {r["account"]: r for r in data["accounts"]}
    entries = defaultdict(list)
    for r in data["postings"]:
        require(r["account"] in accounts, "posting references missing account")
        a = accounts[r["account"]]
        require(
            r["currency"] == a["currency"]
            and a["opened"] <= r["booked"][:10] <= a["closed"],
            "posting date",
        )
        entries[r["account"]].append(r)
    statements = {(r["account"], r["close_day"]): r for r in data["statements"]}
    balances = Counter()
    for key, a in accounts.items():
        seq = sorted(entries[key], key=lambda r: r["seq"])
        if a["bridge"]:
            require(lines[a["bridge"]]["currency"] == a["currency"], "currency")
        credit = debit = pos = 0
        for close in sorted(
            set(MONTHS) | ({a["closed"]} if a["closed"] <= MONTHS[-1] else set())
        ):
            if not a["opened"] <= close <= a["closed"]:
                continue
            while pos < len(seq) and seq[pos]["booked"][:10] <= close:
                r = seq[pos]
                require(
                    r["seq"] == pos + 1
                    and (
                        not r["reversal"]
                        or 0 < r["reversal"] <= pos
                        and r["delta"] == -seq[r["reversal"] - 1]["delta"]
                    ),
                    "sequence",
                )
                credit += max(0, r["delta"])
                debit += max(0, -r["delta"])
                pos += 1
            st = statements.pop((key, close), None)
            if st is None:
                require(
                    ("statements", key, close) in declared,
                    "undeclared missing statement",
                )
                declared.remove(("statements", key, close))
                if close == a["closed"]:
                    require(
                        a["opening"] + credit - debit == 0
                        and (not pos or seq[-1]["booked"][:10] == close),
                        "unsettled account at closure",
                    )
                if a["bridge"]:
                    balances[a["bridge"], close] += a["opening"] + credit - debit
                continue
            require(
                (
                    st["balance"],
                    st["entries"],
                    st["credit"],
                    st["debit"],
                    st["low_seq"],
                    st["high_seq"],
                )
                == (
                    a["opening"] + credit - debit,
                    pos,
                    credit,
                    debit,
                    int(pos > 0),
                    pos,
                ),
                "statement",
            )
            if close == a["closed"]:
                require(
                    st["balance"] == 0 and (not pos or seq[-1]["booked"][:10] == close),
                    "terminal zero control",
                )
            if a["bridge"]:
                balances[a["bridge"], close] += st["balance"]
        if pos < len(seq) and a["closed"] <= MONTHS[-1]:
            tail = seq[pos:]
            require(
                all(
                    r["seq"] == pos + i + 1
                    and MONTHS[-2] < r["booked"][:10] <= a["closed"]
                    for i, r in enumerate(tail)
                )
                and a["opening"] + credit - debit + sum(r["delta"] for r in tail) == 0,
                "closing event",
            )
            pos = len(seq)
        require(pos == len(seq), "uncovered booking interval")
    require(not statements, "extra balances")
    for (bridge, day), value in balances.items():
        require(0 <= value <= lines[bridge]["committed"], "overdrawn")
    rates = {(r["trade"], r["valued"]) for r in data["marks"]}
    for t in data["trade_register"]:
        for d in MONTHS:
            if status(t, d) == "active" and (t["instrument"], d) not in rates:
                missing = ("marks", t["instrument"], d)
                require(missing in declared, "missing mark")
                declared.remove(missing)
    require(not declared, "invalid gap declaration")


def master(p):
    return {
        "available": max(p["recorded"][:10], p["valid_from"]),
        "_id": p["party"],
        "legal_name": p["legal_name"],
        "aliases": p["aliases"].split("|"),
        "jurisdiction": p["jurisdiction"],
        "registration": p["registration"],
        "tax_id": p["tax_id"],
        "address": {"postal": p["postal"], "city": p["city"]},
        "incorporated": p["formed"],
    }


def record_replay(origin, part, receipt):
    path = origin / f"{part}.{receipt['packet_digest']}.replay.json"
    if not path.exists():
        with path.open("x") as out:
            out.write(canonical(receipt))
    require(json.loads(path.read_text()) == receipt, "replay receipt conflict")


def diagnose_postings(reader, parts):
    """A failed count/read can be explained but never authorize a release."""
    origin = root() / "private" / reader.name
    for part in parts:
        issued = json.loads((origin / f"{part}.control").read_text())
        require(issued == reader.manifest["parts"][str(part)], "source control drift")
        # Raw records are used only for quarantined comparisons against the issued
        # control. They are never returned to the query, identity or proof path.
        raw = reader.rows("postings", part, verify=False)
        if len(raw) <= issued["postings"][0]:
            continue
        rows = [dict(zip(FIELDS["postings"], row, strict=True)) for row in raw]
        _, receipt = posting_receipt(rows, issued["postings"])
        record_replay(origin, part, receipt)
        raise ReplayedPacket(receipt)


def issue(reader, folder, write):
    name = reader.name
    tables = reader.manifest
    parts = sorted(map(int, tables["parts"]))
    try:
        counts(reader)
    except ValueError as exc:
        if str(exc) == "postings universe":
            diagnose_postings(reader, parts)
        raise
    expanded = bool(tables.get("credit"))
    companies = [
        master(r) for i in parts for r in reader.read_part(i, ["parties"])["parties"]
    ]
    by_time = {}
    cutoffs = sorted({p["available"] for p in companies})
    for cut in cutoffs:
        by_time[cut] = Resolver(
            [p for p in companies if p["available"] <= cut],
            RESTRICTED["resolution"] if expanded else None,
        )
    registers = {}
    for i in parts:
        for r in reader.read_part(i, ["parties"])["parties"]:
            registers.setdefault(r["registration"], []).append(r)

    def resolve_registration(code, day):
        choices = {
            (r["jurisdiction"], r["party"])
            for r in registers[code]
            if r["valid_from"] <= day <= r["valid_until"] and r["recorded"][:10] <= day
        }
        require(len(choices) == 1, "ambiguous registration authority")
        return next(iter(choices))[1]

    summary = Counter()
    if tables.get("operational"):
        from harbor.reconcile import issued_records

        for part in parts:
            issued_records(reader, part)
    proof = Proof(name, tables)
    idx = folder / (name + ".sqlite")
    with closing(sqlite3.connect(idx)) as ix:
        ix.executescript(
            """CREATE TABLE decisions(directory,local_id,status,kyc,reason,candidates,options,may_miss,packet,valid_from,valid_until,recorded,PRIMARY KEY(directory,local_id,valid_from,recorded));
        CREATE INDEX by_packet ON decisions(packet);
        CREATE TABLE directory(kind,id,label,search,packet,valid_from,valid_until,recorded);
        CREATE INDEX by_id ON directory(id);
        CREATE INDEX by_kind ON directory(kind,packet);"""
        )
        if tables.get("operational"):
            ix.execute(
                "create table binding(name text primary key,generation text not null)"
            )
            ix.execute("insert into binding values(?,?)", (name, tables["generation"]))
        for i, packets in reader.covers().items():
            try:
                rows = reader.read_cover(i, FIELDS)
            except ValueError as exc:
                if str(exc) == "source inventory mismatch postings":
                    diagnose_postings(reader, packets)
                raise
            origin = root() / "private" / name
            gaps = []
            for packet in packets:
                contract = json.loads((origin / f"{packet}.issued").read_text())
                inventories = tables["parts"][str(packet)]
                require(
                    contract == {t: inventories[t] for t in REGISTERS}, "issuance drift"
                )
                require(
                    json.loads((origin / f"{packet}.control").read_text())
                    == inventories,
                    "source control drift",
                )
                gaps.extend(tables.get("declared_gaps", {}).get(str(packet), []))
            verify(rows, gaps)
            proof.observe(rows)
            if tables.get("credit"):
                require(
                    tables["credit"] == credit.INVENTORY, "unrecognized credit edition"
                )
                extra = reader.read_cover(i, credit.FIELDS)
                for table, events in extra.items():
                    key = credit.FIELDS[table][0]
                    require(
                        len({(r[key], r["recorded"]) for r in events}) == len(events),
                        "ambiguous credit version",
                    )
                    require(
                        all(r["valid_from"] <= r["valid_until"] for r in events),
                        "reversed dates",
                    )
                    if table in credit.PATHS:
                        from scripts.credit_shapes import validated_links

                        for a, b, c in validated_links(table, events):
                            write(a, b, c, credit.BASE + name + ":" + table)
            ns = H + name + ":" + str(i)

            def locate(kind, key, label, terms, r, i=i):
                ix.execute(
                    "INSERT INTO directory VALUES(?,?,?,?,?,?,?,?)",
                    (
                        kind,
                        key,
                        label,
                        " ".join([key, label, *terms]).casefold(),
                        i,
                        r.get("valid_from", r.get("opened", START)),
                        r.get("valid_until", r.get("closed", OPEN)),
                        r["recorded"],
                    ),
                )

            here = set()
            for p in rows["parties"]:
                here.add(p["party"])
                locate(
                    "parties",
                    p["party"],
                    p["legal_name"],
                    [p["registration"], p["aliases"], p["jurisdiction"]],
                    p,
                )
                write(
                    H + p["party"],
                    str(rdflib.RDF.type),
                    H + "Person" if p["kind"] == "person" else E + "LegalEntity",
                    ns,
                )
            for d in DIRS.values():
                for r in rows[d]:
                    ident = r[FIELDS[d][0]]
                    as_of = max(r["valid_from"], r["recorded"][:10])
                    eligible = [x for x in cutoffs if x <= as_of]
                    require(eligible, "identity before master directory")
                    how, k, why, rank = by_time[max(eligible)].match(
                        d, r, as_of=as_of if expanded else None
                    )
                    summary[how] += 1
                    options = (
                        [resolve_registration(q, as_of) for q in r["bounds"].split(",")]
                        if r["authority"]
                        == credit.RULES["rules"]["identity"]["authority"]
                        and r["bounds"]
                        else []
                    )
                    require(how != "matched" or k in here, "cross-partition identity")
                    require(set(options) <= here, "cross-partition alternatives")
                    require(
                        k or options or len(packets) == len(parts),
                        "unbounded identity needs a global covering partition",
                    )
                    if options:
                        require(
                            r["authority"] == "Registry"
                            and len(options) == len(set(options)),
                            "registry scope",
                        )
                    ix.execute(
                        "INSERT INTO decisions VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                        (
                            d,
                            ident,
                            how,
                            k,
                            why,
                            canonical(rank),
                            canonical(options),
                            r["may_miss"] if options else 1,
                            i,
                            r["valid_from"],
                            r["valid_until"],
                            r["recorded"],
                        ),
                    )
                    if k:
                        write(
                            H
                            + d
                            + ":"
                            + ident
                            + ":"
                            + r["valid_from"]
                            + ":"
                            + r["valid_until"]
                            + ":"
                            + r["recorded"],
                            H + "resolvedTo",
                            H + k,
                            ns,
                        )
                    locate(d, ident, r[FIELDS[d][1]], [r[FIELDS[d][2]]], r)
            for t in ["accounts", "lines", "sureties", "trades", "pledges"]:
                for r in rows[t]:
                    k = r[FIELDS[t][0]]
                    locate(t, k, k, [], r)
            dates = {START, *MONTHS}
            for e in rows["edges"]:
                require({e["holder"], e["investee"]} <= here, "dangling edge")
                dates.update([e["valid_from"], e["recorded"][:10]])
                if e["valid_until"] != OPEN:
                    dates.add(dateplus(e["valid_until"], 1))
                write(H + e["holder"], H + "assertion", H + e["edge"], ns)
                write(H + e["edge"], H + "to", H + e["investee"], ns)
                write(
                    H + e["edge"],
                    H + "validity",
                    H
                    + ":".join(
                        (
                            e["right"],
                            e["valid_from"],
                            e["valid_until"],
                            e["recorded"][:10],
                            str(e["disputed"]),
                        )
                    ),
                    ns,
                )
            # Only a boundary can change the active graph.
            dates = {
                START,
                *(r["valid_from"] for r in rows["edges"]),
                *(
                    dateplus(r["valid_until"], 1)
                    for r in rows["edges"]
                    if r["valid_until"] != OPEN
                ),
            }
            contexts = set()
            if tables.get("operational"):
                from harbor.graph import edge_context

                for e in rows["edges"]:
                    write(
                        H + e["holder"],
                        E + "controlsDirectly",
                        H + e["investee"],
                        edge_context(name, e),
                    )
                dates = set()
            for day, cut in itertools.product(
                dates, {START, *(r["recorded"][:10] for r in rows["edges"])}
            ):
                pairs = direct(rows["edges"], day, cut)
                graph = graphname(name, i, pairs)
                if graph in contexts:
                    continue
                contexts.add(graph)
                for a, b in pairs:
                    write(H + a, E + "controlsDirectly", H + b, graph)
            ix.commit()
            if i % 10 == 0:
                print("verified", name, i, dict(summary), flush=True)
    proof.result()
    (folder / (name + ".json")).write_text(canonical(tables))
    return {
        "domain": tables["domain"],
        "index": tables["generation"] if tables.get("operational") else sha(idx),
        "manifest": tables.get("generation") or digest(tables),
        "decisions": dict(summary),
    }


def publish(bundle, names, baseline=None):
    folder = root() / "bundles" / bundle
    folder.mkdir(parents=True, exist_ok=False)
    private(root() / "secrets" / "graph")
    data = {
        "releases": {},
        "catalog": digest(FIELDS),
        "bundle": bundle,
        "editions": EDITIONS,
    }
    with gzip.open(folder / "graph.nq.gz", "wt", compresslevel=2) as stream:

        def write(s, p, o, g):
            stream.write(f"<{s}> <{p}> <{o}> <{g}> .\n")

        ont = rdflib.Graph()
        for f in ["esi/finance.ttl", "esi/fibo.ttl", "harbor/analytics.ttl"]:
            ont.parse(f, format="turtle")
        if bundle.startswith("credit2_") or any(credit.expanded(n) for n in names):
            from scripts.credit_shapes import validate_definitions

            credit.definitions(ont)
            validate_definitions(ont)
            data["credit_catalog"] = credit.VERSION
            data["cover_version"] = credit.COVER_VERSION
            data["knowledge"] = credit.KNOWLEDGE
        if baseline:
            import shutil

            from scripts.verify_runtime import check_bundle

            prior = check_bundle(baseline)
            require(
                prior["catalog"] == data["catalog"] and prior["editions"] == EDITIONS,
                "incompatible baseline",
            )
            require(
                not set(prior["releases"]).intersection(names), "population collision"
            )
            # Carry the credit bindings with the inherited indexes. Otherwise a
            # full credit portfolio silently becomes a basic corporate release.
            inherited = prior.get("credit_releases", [])
            if inherited:
                require(
                    set(inherited) <= prior["releases"].keys()
                    and prior.get("credit_catalog") == data.get("credit_catalog") == credit.VERSION
                    and prior.get("cover_version") == data.get("cover_version") == credit.COVER_VERSION,
                    "incompatible credit baseline",
                )
                data["credit_releases"] = list(inherited)
            for old, info in prior["releases"].items():
                for suffix in (".sqlite", ".json"):
                    shutil.copyfile(baseline / (old + suffix), folder / (old + suffix))
                data["releases"][old] = info
            with gzip.open(baseline / "graph.nq.gz", "rt") as previous:
                for row in previous:
                    if (
                        not row.rstrip().endswith(("<" + H + "ontology> .",))
                        and "<" + H + "reference:" not in row
                    ):
                        stream.write(row)
        for line in ont.serialize(format="nt").splitlines():
            if line:
                stream.write(line.rsplit(" .", 1)[0] + " <" + H + "ontology> .\n")
        for version in EDITIONS:
            for kind, items in reference(version["valid_from"]).items():
                for code, value in items.items():
                    write(
                        H + kind + ":" + code,
                        H + kind,
                        H + value,
                        H + "reference:" + version["id"],
                    )
        for name in names:
            with Reader(name).open() as reader:
                if reader.manifest.get("credit"):
                    data.setdefault("credit_releases", []).append(name)
                data["releases"][name] = issue(reader, folder, write)
    if os.environ.get("HARBOR_OPERATIONAL") == "1":
        import uuid

        data.update(
            operational=True,
            graph=uuid.uuid4().hex + uuid.uuid4().hex,
            release_id=uuid.uuid4().hex,
        )
    else:
        data["graph"] = sha(folder / "graph.nq.gz")
    (folder / "manifest.json").write_text(canonical(data))
    print("ready for Fuseki", bundle, flush=True)


if __name__ == "__main__":
    os.umask(0o077)
    if "--baseline" in sys.argv:
        index = sys.argv.index("--baseline")
        base = sys.argv[index + 1]
        require(base.isalnum() and index + 2 == len(sys.argv), "baseline")
        publish(sys.argv[1], sys.argv[2:index], root() / "bundles" / base)
    else:
        publish(sys.argv[1], sys.argv[2:])
