"""Verified scan, scoped evaluation and separate per-query proof records."""

import json
import os
import sqlite3
import time
from contextlib import ExitStack, closing
from pathlib import Path

import httpx

from esi.integrity import sha

from . import telemetry
from .contract import (
    EDITIONS,
    FIELDS,
    SOURCE,
    digest,
    effective,
    require,
)
from .edition import (
    REFERENCE,
    dated,
    explanation,
    identity_at,
    measure_names,
    validate_policy,
)
from .edition import current as P
from .graph import Graph
from .native import Reader
from .planner import FACTS, NESTED, Evaluation, boolean, finish
from .scoped import local_rows, local_source, referenced
from .semantics import World
from .stream import Stream


def readonly(path):
    db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)
    from .directory import modify_index
    from .operational import selection

    return modify_index(db, selection.get()) if selection.get() else db


def history(plan):
    def uses(x):
        return isinstance(x, list) and (
            (x[0] in NESTED | {"first"} and x[1].split(".")[-1] == "postings")
            or any(uses(v) for v in x[1:])
        )

    return plan.source in ("postings", "movements") or any(
        uses(x) for x in [plan.where, *plan.select.values()]
    )


class Runtime:
    def __init__(self, folder=Path("/release")):
        self.folder = folder
        self.meta = json.loads((folder / "manifest.json").read_text())
        self.version = (
            self.meta.get("release_id")
            if os.getenv("HARBOR_OPERATIONAL") == "1"
            else sha(folder / "manifest.json")
        )
        require(self.version == os.environ["MANIFEST_ID"], "stale manifest")
        if self.meta.get("credit_releases"):
            from . import credit_catalog as catalog

            require(
                self.meta.get("cover_version") == catalog.COVER_VERSION
                and self.meta.get("credit_catalog") == catalog.VERSION
                and self.meta.get("knowledge") == catalog.KNOWLEDGE,
                "unverified policy edition",
            )
            validate_policy(catalog.RULES, catalog.BINDINGS, REFERENCE)
        self.gid = self.meta["graph"]
        require(
            self.gid == os.environ["GRAPH_VERSION"]
            and self.meta["catalog"] == digest(FIELDS)
            and self.meta["editions"] == EDITIONS,
            "graph or schema drift",
        )
        self.key = Path("/run/secrets/graph").read_text().strip()
        self.http = httpx.Client(
            base_url="http://ontology:3030", timeout=60, trust_env=False
        )
        self.stamps = {}
        for name, config in self.meta["releases"].items():
            for ext, label in [("json", "manifest"), ("sqlite", "index")]:
                path = folder / (name + "." + ext)
                if self.meta.get("operational"):
                    if ext == "json":
                        generation = json.loads(path.read_text())["generation"]
                    else:
                        with closing(readonly(path)) as index:
                            generation = index.execute(
                                "select generation from binding where name=?", (name,)
                            ).fetchone()[0]
                            require(
                                index.execute("pragma quick_check").fetchone()
                                == ("ok",),
                                "damaged directory",
                            )
                    require(generation == config[label], "generation mismatch")
                else:
                    require(sha(path) == config[label], "unverified " + label)
                self.stamps[path] = path.stat()

    def check(self):
        if self.meta.get("operational"):
            # Docker bind mounts can change inode identities. Compare the issued
            # generation stored by each publisher, not host filesystem metadata.
            meta = json.loads((self.folder / "manifest.json").read_text())
            require(meta == self.meta, "publication changed")
            for name, record in self.meta["releases"].items():
                inventory = json.loads((self.folder / (name + ".json")).read_text())
                with closing(
                    sqlite3.connect(
                        (self.folder / (name + ".sqlite")).resolve().as_uri()
                        + "?mode=ro&immutable=1",
                        uri=True,
                    )
                ) as ix:
                    key = ix.execute(
                        "select generation from binding where name=?", (name,)
                    ).fetchone()
                require(
                    key == (inventory["generation"],) and key == (record["index"],),
                    "directory generation changed",
                )
            return
        require(
            all(
                (a.st_ino, a.st_mtime_ns, a.st_size)
                == (b.st_ino, b.st_mtime_ns, b.st_size)
                for a, b in [(p.stat(), s) for p, s in self.stamps.items()]
            ),
            "release changed",
        )

    def graph(self, audit):
        self.check()
        return Graph(self.http, self.key, self.gid, audit)

    def domain(self, name):
        require(name in self.meta["releases"], "release unavailable")
        return json.loads((self.folder / (name + ".json")).read_text())["domain"]

    def lookup(
        self,
        name,
        q,
        kind,
        as_of,
        offset=0,
        limit=25,
        cutoff=None,
        reporting="reconstructed",
    ):
        if self.meta.get("operational"):
            from .operational import pin
            from .planner import Plan

            plan = Plan(
                release=name,
                as_of=as_of,
                source="groups",
                interpretation="Directory lookup",
                reporting=reporting,
                cutoff=cutoff or None,
            )
            with pin(plan) as view:
                return self._lookup(
                    name, q, kind, as_of, offset, limit, view["cutoff"][:10]
                )
        return self._lookup(name, q, kind, as_of, offset, limit, as_of)

    def _lookup(self, name, q, kind, as_of, offset, limit, known):
        self.check()
        if name in self.meta.get("credit_releases", []):
            dated(as_of, as_of)
        from .operational import supported

        require(supported(as_of) and offset >= 0 and 1 <= limit <= 100, "lookup")
        self.domain(name)
        with closing(readonly(self.folder / (name + ".sqlite"))) as ix:
            sql = """select kind,id,label from directory where (?='' or kind=?) and instr(search,?)>0
            and valid_from<=? and valid_until>=? and substr(recorded,1,10)<=? order by label,id limit ? offset ?"""
            found = ix.execute(
                sql, (kind, kind, q.casefold(), as_of, as_of, known, limit + 1, offset)
            ).fetchall()
        return {
            "rows": [dict(zip(("source", "id", "name"), r)) for r in found[:limit]],
            "next_offset": offset + limit if len(found) > limit else None,
        }

    def run(self, plan, progress=lambda *_: None):
        from .edition import reporting_policy

        with reporting_policy(plan.release in self.meta.get("credit_releases", [])):
            if plan.release in self.meta.get("credit_releases", []):
                dated(plan.as_of, plan.known_at or plan.as_of)
            if self.meta.get("operational"):
                from .operational import pin

                with pin(plan) as snap:
                    bound = plan.model_copy(update={"known_at": snap["cutoff"][:10]})
                    with telemetry.span("report.evaluate"):
                        telemetry.annotate(
                            reporting=bound.reporting,
                            selected=bool(bound.subjects),
                            category=bound.source if bound.source in FACTS else "other",
                        )
                        result = self._evaluate(bound, progress)
                    result["summary"].update(
                        reporting=snap["mode"],
                        cutoff=snap["cutoff"],
                        positions=snap["positions"],
                        plan_id=digest(plan.model_dump()),
                    )
                    return result
            return self._evaluate(plan, progress)

    def _evaluate(self, plan, progress):
        from . import credit, credit_catalog

        if plan.source in credit_catalog.VIEWS:
            return credit.view(plan, self, progress)
        tic = time.monotonic()
        release = plan.release
        domain = self.domain(release)
        audit = []
        simple = local_source(plan)
        selected = set(plan.subjects)
        if selected:
            with closing(readonly(self.folder / (release + ".sqlite"))) as ix:
                kinds = set()
                for key in selected:
                    ident = {
                        k[0]
                        for k in ix.execute(
                            "select distinct kind from directory where id=? and substr(recorded,1,10)<=?",
                            (key, plan.known_at or plan.as_of),
                        )
                    }
                    require(len(ident) == 1, "unrecognized selection")
                    kinds.update(ident)
                if plan.subject_scope == "group_members":
                    require(
                        kinds == {"parties"},
                        "select legal party identifiers for group membership",
                    )
                if kinds <= (
                    {plan.source}
                    | {
                        "postings": {"accounts"},
                        "statements": {"accounts"},
                        "marks": {"trades"},
                    }.get(plan.source, set())
                ):
                    simple = local_source(plan.model_copy(update={"subjects": []}))
                elif plan.source in ("groups", "parties", "movements") and kinds != {
                    "parties"
                }:
                    mapped = set()
                    for key in selected:
                        if ix.execute(
                            "SELECT 1 FROM directory WHERE kind='parties' and id=?",
                            (key,),
                        ).fetchone():
                            mapped.add(key)
                        else:
                            versions = ix.execute(
                                "SELECT valid_from,valid_until,recorded,kyc FROM decisions WHERE local_id=?",
                                (key,),
                            )
                            match = identity_at(
                                versions, plan.as_of, plan.known_at or plan.as_of
                            )
                            require(
                                match and match[3],
                                "no unique accepted legal owner for this key",
                            )
                            mapped.add(match[3])
                    selected = mapped
        graph = self.graph(audit) if not simple else None
        day = plan.as_of
        cut = plan.known_at or day
        expanded = release in self.meta.get("credit_releases", [])
        rules = credit_catalog.read_policy(graph) if expanded and graph else None
        ref = graph.reference(day) if graph else None
        scan_book = any(m[0] == "book_share" for m in plan.measures.values())
        require(not scan_book or domain != "retail", "corporate scope required")
        items = Stream(plan) if Stream.eligible(plan) else []
        unknown = 0
        book = 0
        missing = 0
        unassigned = 0
        considered = 0
        problems = 0
        ledger = history(plan)
        temporal = bool(
            set(referenced([plan.select, plan.where]))
            & {"historical_root", "reporting_root"}
        )
        with (
            closing(readonly(self.folder / (release + ".sqlite"))) as ix,
            Reader(release).open({SOURCE[t] for t in simple} if simple else None) as db,
            ExitStack() as scratch,
        ):
            require(
                (db.manifest.get("generation") or digest(db.manifest))
                == self.meta["releases"][release]["manifest"],
                "inventory drift",
            )
            packets = list(db.covers())
            if selected and not scan_book:
                packets = sorted(
                    {
                        v[0]
                        for k in selected
                        for v in ix.execute(
                            "select distinct packet from directory where id=?", (k,)
                        )
                    }
                )
                require(packets, "unrecognized selection")
            if plan.source == "fx":
                packets = [0]
            rates = (
                effective(
                    db.read_cover(0, ["fx"])["fx"],
                    day,
                    cut,
                    ("currency", "quote", "valued", "rate_type"),
                )
                if not simple
                else []
            )
            fx = {
                r["currency"]: r["rate"]
                for r in rates
                if r["valued"] == day
                and r["recorded"][:10] <= cut
                and r["quote"] == P["currency"]["quote"]
                and r["rate_type"] == P["currency"]["rate"]
            }
            require(
                (
                    fx.get(P["currency"]["quote"])
                    in (None, P["rules"]["fx"]["quotePerUnit"])
                )
                and all(r > 0 for r in fx.values()),
                "invalid FX",
            )
            for j, i in enumerate(packets):
                progress(j, len(packets))
                if (
                    simple
                    and isinstance(items, Stream)
                    and db.manifest.get("operational")
                ):
                    for packet in db.covers()[i]:
                        chunk = db.read_part(packet, simple)
                        w = local_rows(chunk, plan, packet)
                        stats = [0, 0, 0]
                        self._collect(w, Evaluation(w), plan, selected, items, stats)
                        considered += stats[0]
                        unknown += stats[1]
                        problems += stats[2]
                    continue
                if simple:
                    data = db.read_cover(i, simple)
                    w = local_rows(data, plan, i)
                else:
                    data = db.read_cover(i, set(FIELDS) - {"fx", "postings"})
                    if rules:
                        require(
                            db.manifest["credit"] == credit_catalog.INVENTORY,
                            "unverified lending inventory",
                        )
                        claims = credit.rows_at(
                            db.read_cover(i, ["liabilities", "obligations"]), day, cut
                        )
                        data["verified_joint"] = credit.joint_claims(claims, rules)
                        data["assigned_primary"] = {
                            o["facility"]: o["borrower_id"]
                            for o in claims["obligations"]
                        }
                        require(
                            all(
                                data["assigned_primary"][o["facility"]]
                                == o["borrower_id"]
                                for o in claims["obligations"]
                            ),
                            "conflicting primary assignments",
                        )
                        data["compare_members"] = plan.source == "groups" and bool(
                            set(referenced([plan.select, plan.where]))
                            & set(credit_catalog.BINDINGS["derived"]["groups"].split())
                        )
                    statements = {
                        r["account"]
                        for r in data["statements"]
                        if r["close_day"] == day and r["recorded"][:10] <= cut
                    }
                    reconstruct = any(
                        r["opened"] <= day <= r["closed"]
                        and r["account"] not in statements
                        for r in data["accounts"]
                    )
                    use_entries = (
                        ledger
                        or reconstruct
                        or P["rules"]["ledger"]["requireReconciliation"]
                    )
                    if use_entries and not ledger and db.manifest.get("operational"):
                        from .ledger import AccountEntries
                        from .native import root as state_root

                        entries = scratch.enter_context(
                            closing(AccountEntries(state_root(), day, cut))
                        )
                        for part in db.covers()[i]:
                            entries.extend(db.read_part(part, ["postings"])["postings"])
                        data["postings"] = entries
                    elif use_entries:
                        data.update(db.read_cover(i, ["postings"]))
                    data["fx"] = rates
                    w = World(
                        data,
                        ix,
                        graph,
                        release,
                        i,
                        day,
                        cut,
                        fx,
                        ref,
                        plan.since,
                        plan.membership_at,
                        use_entries,
                        db.manifest.get("admit_reconstruction", False),
                        plan.date_basis,
                        plan.source == "movements",
                        db.manifest.get("entry_controls", {}).get(day, {}),
                        temporal,
                    )
                book += w.book
                missing += w.missing
                unassigned += w.unassigned
                ev = Evaluation(w)
                self._collect(w, ev, plan, selected, items, stats := [0, 0, 0])
                considered += stats[0]
                unknown += stats[1]
                problems += stats[2]
                del ev, w, data
            audit.extend(db.audit)
        progress(len(packets), len(packets))
        require(
            not scan_book or len(packets) == len(db.covers()),
            "denominator scope",
        )
        rows = finish(
            plan,
            items,
            None if missing else book,
            unknown or (unassigned if scan_book else 0),
        )
        self.check()
        summary = {
            "release": release,
            "as_of": day,
            "known_at": cut,
            "membership_at": plan.membership_at or day,
            "starting_rows": considered,
            "matched": len(items),
            "completion": "verified",
            "graph_version": self.gid if graph else None,
            "inventory_version": self.meta["releases"][release]["manifest"],
            "predicate_unknown": unknown,
            "rows_with_nulls": problems,
            "status": (
                "partial"
                if unknown or problems or (scan_book and (missing or unassigned))
                else "complete"
                if items
                else "empty"
            ),
            "intent": plan.interpretation,
            "plan_id": digest(plan.model_dump()),
            "sources": sorted({r[0] for r in audit}),
            "seconds": round(time.monotonic() - tic, 3),
        }
        if expanded:
            fields = set(referenced([plan.select, plan.where]))
            names = measure_names(fields, plan.reduction_pct is not None)
            mapping = {
                alias: measure_names(set(referenced(expr)))
                for alias, expr in plan.select.items()
            }
            for alias, expression in [*plan.measures.items(), *plan.derive.items()]:
                parents = {
                    k
                    for operand in expression[1:]
                    if isinstance(operand, str)
                    for k in mapping.get(operand, [])
                }
                mapping[alias] = sorted(parents | {"aggregate"})
            if (plan.measures or plan.derive) and "aggregate" not in names:
                names.append("aggregate")
            definitions = {k: explanation(k, day, cut) for k in names}
            summary.update(
                binding=credit_catalog.VERSION,
                definition=(
                    definitions[names[0]]
                    if names
                    else {
                        "measure": "source observation",
                        "source": plan.source,
                        "as_of": day,
                        "known_by": cut,
                        "edition": credit_catalog.VERSION,
                    }
                ),
                definitions=definitions,
                fields=sorted(fields),
                population=plan.source,
                result_type="source observation" if not names else "policy measure",
                applied_measures=mapping,
            )
        if plan.source == "movements":
            summary.update(
                attribution="confirmed joint servicing links only",
                window_start=plan.since or "2023-01-01",
                date_basis=plan.date_basis,
            )
        if scan_book:
            summary.update(
                book_usd=None if missing else book, unassigned_usd=unassigned
            )
        return {"summary": summary, "rows": rows, "audit": audit}

    def _collect(self, w, ev, plan, selected, items, stats):
        if plan.subject_scope == "group_members":
            # Partition-local, dated roots come from the verified ownership closure.
            # Unknown control cannot support a member disclosure, even for the anchor.
            roots = set()
            for anchor in selected:
                party = w.byid.get(("parties", anchor))
                if party is None:
                    continue
                root = party.get("root")
                if not root:
                    stats[1] += 1
                    continue
                roots.add(root)
            if not roots:
                return
            selected = {
                row["party"] for row in w.rows["parties"] if row.get("root") in roots
            }
            if not selected:
                return
            for root in roots:
                stats[1] += len(w.desc.get(root, set()) & w.quarantine)
        for r in w.rows[plan.source]:
            kind, key = r["_key"]
            if (
                kind == "groups"
                and selected
                and selected.intersection(w.quarantine & w.desc.get(key, set()))
                and key not in selected
            ):
                stats[1] += 1
                continue
            subject = (
                r.get("party") if kind in ("parties", "groups") else r.get("owner")
            )
            identifier = key[0] if isinstance(key, tuple) else key
            if selected and not selected.intersection(
                (
                    identifier,
                    subject,
                    *(
                        r.get(k)
                        for k in (
                            "account",
                            "facility",
                            "trade",
                            "party",
                            "cif",
                            "borrower_id",
                            "subject_id",
                            "cp_id",
                            "obligor",
                        )
                    ),
                )
            ):
                if (
                    kind == "groups"
                    and selected.intersection(w.desc.get(key, set()) - w.quarantine)
                    or selected.intersection(r.get("_holders", ()))
                    or kind == "accounts"
                    and any(
                        x.get("owner") in selected and x["role"] == "owner"
                        for x in w.links["accounts", r["account"]].get("holders", ())
                    )
                    or kind == "postings"
                    and r.get("_cif") in selected
                    or kind == "lines"
                    and any(
                        r in w.links["parties", k].get("obligations", ())
                        for k in selected
                    )
                ):
                    pass
                elif r.get("_choice") and selected.intersection(
                    w.options[r["_choice"]]
                ):
                    if boolean(ev.value(plan.where, r)) is not False:
                        stats[1] += 1
                    continue
                else:
                    continue
            stats[0] += 1
            decision = boolean(ev.value(plan.where, r))
            if decision is None:
                stats[1] += 1
                continue
            if not decision:
                continue
            values = {label: ev.value(expr, r) for label, expr in plan.select.items()}
            if any(
                v is None
                and str(plan.select[k])
                not in ("$attribution_issue", "$grade_issue", "$ownership_issue")
                for k, v in values.items()
            ):
                stats[2] += 1
            values["_ref"] = [w.packet, kind, key]
            native = {}
            for k, expr in plan.select.items():
                units = ev.units(expr, {"row": r})
                require(len(units) <= 1, "incompatible units in expression")
                if units:
                    native[k] = next(iter(units))
            if native:
                values["_native"] = native
            if plan.measures and "$collateral_usd" in plan.select.values():
                values["_assets"] = [
                    (x[P["rules"]["aggregate"]["assetKey"]], x["usd"])
                    for x in w.links[kind, key]["pledges"]
                ]
            if not plan.measures and kind in ("parties", "groups", "movements"):
                rel = w.links[kind, key]
                values["_evidence"] = {
                    t: [x["_key"][1] for x in rel[t]]
                    for t in [
                        "accounts",
                        "lines",
                        "sureties",
                        "trades",
                        "ratings",
                        "filings",
                        "pledges",
                        "limits",
                        "edges",
                    ]
                    if rel[t]
                }
                if "_included" in r:
                    values["_evidence"].update(
                        included_facilities=r["_included"],
                        excluded_joint_only=r["_excluded"],
                        acquired_members=r.get("_acquired", []),
                    )
                if kind == "movements":
                    values["_evidence"]["postings"] = [
                        x["_key"][1] for x in rel["postings"]
                    ]
                else:
                    values["_scope"] = {
                        q: r.get(q)
                        for q in (
                            "scope",
                            "gross_usd",
                            "undrawn_usd",
                            "primary_undrawn_usd",
                            "limit_usd",
                            "party",
                            "root",
                        )
                    }
            require(
                isinstance(items, Stream) or len(items) < 300000,
                "result exceeds private job capacity, narrow the selection or reporting window",
            )
            items.append(values)
