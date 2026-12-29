"""Authenticated request lifecycle. Only private job outputs and decisions persist here."""

import gzip
import hashlib
import json
import re
import secrets
import sqlite3
import threading
import time
import traceback
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path

from pydantic import ValidationError

from . import credit_catalog, telemetry
from .contract import (
    GRADES,
    KEYS,
    MONTHS,
    SOURCE,
    canonical,
    digest,
    require,
)
from .edition import RESTRICTED, compute, qualifies, reporting_policy
from .edition import current as P
from .native import root
from .planner import (
    DECISIONS,
    FACTS,
    OPS,
    RELS,
    OperandError,
    Plan,
    field_type,
    fields,
    summary_plan,
    total,
)
from .runtime import Runtime
from .vocabulary import DEFINITIONS, RELATIONS, aggregate_contract


class Denied(Exception):
    pass


def allow(condition):
    if not condition:
        raise Denied()


def access_file(filename="permissions.json"):
    from .operational import location

    path = location("access") / filename
    # Docker Desktop can briefly hide a host file during an atomic rename.
    # Never authorize using a cached policy or substitute an empty grant list.
    for delay in (0, 0.01, 0.03, 0.08, 0.15):
        if delay:
            time.sleep(delay)
        try:
            value = json.loads(path.read_text())
            if isinstance(value, dict):
                return value
        except (OSError, ValueError):
            continue
    raise Denied()


def public(row):
    return {k: v for k, v in row.items() if not k.startswith("_")}


def scenario(r, percent, assess):
    # A saved scope can be displayed after the calculation worker has exited.
    with reporting_policy(r.get("_credit", True)):
        return _scenario(r, percent, assess)


def scenario_base(r):
    return (
        P["scenario"]["base"]
        if r.get("_credit") or "primary_undrawn_usd" in r
        else P["rules"]["scenario"]["fallback"]
    )


def _scenario(r, percent, assess):
    require(
        type(percent) == int
        and P["rules"]["scenario"]["minimum"]
        <= percent
        <= P["rules"]["scenario"]["maximum"],
        "percentage range",
    )
    gross = r["gross_usd"]
    amount = r.get(scenario_base(r))
    cap = r["limit_usd"]
    require(
        gross is not None and (amount is not None or not percent), "incomplete exposure"
    )
    delta = compute("scenario", "reduction", base=amount or 0, percent=percent)
    new = compute("scenario", "result", gross=gross, reduction=delta)
    out = {
        "booked_usd": gross,
        "hypothetical_usd": new,
        "reduction_usd": delta,
        "scope": r["scope"],
        "read_only": True,
        "undrawn_usd": amount,
        "reduction_pct": percent,
        "rounding": (
            "floor"
            if P["rules"]["scenario"]["reduction"][0] == "floorPercent"
            else P["currency"]["rounding"].replace("-", " ")
        )
        + " "
        + P["scenario"]["rounding"],
    }
    if assess:
        out.update(
            limit_usd=cap,
            headroom_usd=(
                compute("limits", "headroom", cap=cap, observed=new) if cap else None
            ),
            breach=qualifies("limit", {"excess": max(0, new - cap)}) if cap else None,
            excess_usd=(
                compute("limits", "excess", cap=cap, observed=new) if cap else None
            ),
            decision="assessed" if cap else "no verified applicable approval",
        )
    return out


def displayed(row, plan):
    result = public(row)
    if plan.reduction_pct is None:
        return result
    scope = row.get("_scope")
    require(scope is not None, "scenario requires a supported exposure scope")
    with reporting_policy(scope.get("_credit", True)):
        base = scenario_base(scope)
        complete = scope["gross_usd"] is not None and (
            scope.get(base) is not None or not plan.reduction_pct
        )
    change = scenario(scope, plan.reduction_pct, True) if complete else {}
    result.update(
        reduction_usd=change.get("reduction_usd"),
        hypothetical_usd=change.get("hypothetical_usd"),
        projected_headroom_usd=change.get("headroom_usd"),
        projected_breach=change.get("breach"),
    )
    return result


class Service:
    def __init__(self, rt=None, store=None, credentials=Path("/run/secrets")):
        self.rt = rt or Runtime()
        self.base = store or root()
        self.credentials = credentials
        self.base.mkdir(parents=True, exist_ok=True)
        self.pool = ThreadPoolExecutor(max_workers=2)
        self.db = self.base / "jobs.sqlite"
        with self.tx() as c:
            c.executescript("""CREATE TABLE IF NOT EXISTS jobs(
             id TEXT PRIMARY KEY,owner TEXT,role TEXT,session TEXT,version TEXT,idem TEXT,plan TEXT,state TEXT,done INTEGER,n INTEGER,expiration INTEGER,checksum TEXT,error TEXT,channel TEXT,
             UNIQUE(owner,session,version,idem));
             CREATE TABLE IF NOT EXISTS releases(audience TEXT,cohort TEXT,measure TEXT,version TEXT,stamp REAL);
             CREATE TABLE IF NOT EXISTS actions(stamp REAL,actor TEXT,session TEXT,channel TEXT,action TEXT,job TEXT,receipt TEXT);
             CREATE TABLE IF NOT EXISTS pages(id TEXT PRIMARY KEY, job TEXT,position INTEGER,checksum TEXT);
             CREATE TABLE IF NOT EXISTS publications(id TEXT PRIMARY KEY,owner TEXT,role TEXT,plan TEXT,document BLOB,issued TEXT,version TEXT);
             CREATE TABLE IF NOT EXISTS revoked(owner TEXT PRIMARY KEY);""")
            c.execute(
                "UPDATE jobs SET state='failed',error='interrupted before verified completion' WHERE state IN ('running','queued')"
            )
        self._signals = {}
        self._signals_lock = threading.Lock()
        self.shutdown = threading.Event()
        threading.Thread(target=self.clean, daemon=True).start()

    def completion(self, headers, ticket):
        """Subscribe under the same transaction that checks job state."""
        who, _, session = self.authorize(headers)
        self.rt.check()
        with self.tx() as c:
            job = self.job(c, ticket, who, session)
            if job["state"] in ("queued", "running"):
                with self._signals_lock:
                    return self._signals.setdefault(ticket, Future())
        return None

    def _notify(self, ticket):
        # The terminal update must be committed before waking any readers.
        with self._signals_lock:
            signal = self._signals.pop(ticket, None)
        if signal is not None:
            signal.set_result(None)

    def clean(self):
        while not self.shutdown.wait(60):
            expired = []
            with self.tx() as c:
                for row in c.execute(
                    "SELECT id FROM jobs WHERE expiration<? AND state!='expired'",
                    (time.time(),),
                ).fetchall():
                    c.execute(
                        "UPDATE jobs SET plan='',state='expired' WHERE id=?", (row[0],)
                    )
                    c.execute("DELETE FROM pages WHERE job=?", (row[0],))
                    (self.base / (row[0] + ".gz")).unlink(missing_ok=True)
                    expired.append(row[0])
            for ticket in expired:
                self._notify(ticket)

    @contextmanager
    def tx(self):
        c = sqlite3.connect(self.db, timeout=30)
        c.row_factory = sqlite3.Row
        try:
            with c:
                c.execute("BEGIN IMMEDIATE")
                yield c
        finally:
            c.close()

    def current(self, c, who, expected=None):
        roles = json.loads((self.credentials / "grants.json").read_text())
        from .operational import enabled, location

        if enabled():
            permissions = access_file()
            roles = permissions["grants"]
            allow(who not in permissions["revoked"])
            # Each individual suspension is a separate entry. No shared
            # permission file changes while another analyst reads a page.
            try:
                suspended = {
                    f.name for f in (location("access") / "suspended").iterdir()
                }
            except OSError as exc:
                raise Denied() from exc
            allow(who not in suspended)
        role = roles.get(who)
        allow(
            role
            and role != "denied"
            and (not expected or role == expected)
            and not c.execute("SELECT 1 FROM revoked WHERE owner=?", (who,)).fetchone()
        )
        return role

    def authorize(self, headers):
        token = headers.get("authorization", "")
        session = headers.get("x-interaction", "")
        allow(
            token.startswith("Bearer ")
            and re.fullmatch(r"[A-Za-z0-9_-]{16,80}", session)
        )
        from .operational import enabled

        if enabled():
            from .session import verify

            keys = access_file("session-keys.json")
            who = verify(token[7:], session, keys)
            allow(who is not None)
        else:
            who = hashlib.sha256(token[7:].encode()).hexdigest()
        with self.tx() as c:
            role = self.current(c, who)
        return who, role, session

    def domains(self, role):
        return [
            n
            for n, m in self.rt.meta["releases"].items()
            if role == "combined"
            or (self.rt.domain(n) == "retail") == (role == "retail")
        ]

    def policy(self, plan, role):
        controls = RESTRICTED["disclosure"]
        allow(plan.release in self.domains(role))
        if plan.reduction_pct is not None:
            allow(role in {"analyst", "combined"})
        if plan.source in credit_catalog.VIEWS:
            allow(
                role in controls["creditRoles"]
                and plan.release in self.rt.meta.get("credit_releases", [])
            )
        if plan.subject_scope == "group_members":
            allow(
                role in {"analyst", "combined"}
                and plan.source in controls["memberSources"]
                and bool(plan.subjects)
            )
        if role.startswith("aggregate"):
            allow(
                plan.source == controls["source"]
                and plan.select == controls["select"]
                and plan.measures == controls["measures"]
                and not (
                    plan.group_by
                    or plan.derive
                    or plan.subjects
                    or plan.since
                    or plan.membership_at
                    or plan.known_at
                    or plan.rank_by
                    or plan.order
                )
            )
            q = plan.where
            allow(
                q is True
                or isinstance(q, list)
                and len(q) == 3
                and q[0] == "eq"
                and q[1] in controls["dimensions"]
                and isinstance(q[2], str)
                and not q[2].startswith("$")
            )
        if role == "relationship":
            grant = self.base / "relationship.json"
            allow(grant.exists())
            permitted = json.loads(grant.read_text())
            allow(
                plan.source == "groups"
                and len(plan.subjects) == 1
                and plan.subjects[0] in permitted.get(plan.release, [])
                and plan.where is True
                and not plan.measures
                and not plan.derive
                and all(isinstance(v, str) for v in plan.select.values())
                and set(plan.select.values()) <= set(controls["relationshipFields"])
            )
        if role == "scenario":
            allow(
                plan.source in controls["scenarioSources"]
                and all(
                    word not in canonical([plan.where, plan.select, plan.measures])
                    for word in controls["scenarioDenied"]
                )
            )

    def job(self, c, jid, who, session):
        j = c.execute(
            "SELECT * FROM jobs WHERE id=? AND owner=? AND session=? AND version=?",
            (jid, who, session, self.rt.version),
        ).fetchone()
        allow(j is not None)
        self.current(c, who, j["role"])
        if j["expiration"] <= time.time():
            raise ValueError("expired")
        self.policy(Plan.model_validate_json(j["plan"]), j["role"])
        return j

    def worker(self, jid, who, session):
        def progress(i, n):
            with self.tx() as c:
                j = self.job(c, jid, who, session)
                allow(j["state"] in ("running", "queued"))
                c.execute(
                    "UPDATE jobs SET state='running',done=?,n=? WHERE id=?", (i, n, jid)
                )

        try:
            with self.tx() as c:
                j = self.job(c, jid, who, session)
            plan = Plan.model_validate_json(j["plan"])
            from .operational import parent_cut

            prior_positions = {}
            if plan.parent_ticket and self.rt.meta.get("operational"):
                with self.tx() as c:
                    parent = self.job(c, plan.parent_ticket, who, session)
                    raw = gzip.decompress(
                        (self.base / (parent["id"] + ".gz")).read_bytes()
                    )
                    require(
                        hashlib.sha256(raw).hexdigest() == parent["checksum"],
                        "prior report integrity",
                    )
                    prior_positions = json.loads(raw)["summary"]["positions"]
            token = parent_cut.set(prior_positions)
            try:
                result = self.rt.run(plan, progress)
            finally:
                parent_cut.reset(token)
            raw = canonical(result).encode()
            checksum = hashlib.sha256(raw).hexdigest()
            blob = gzip.compress(raw, compresslevel=1)
            with self.tx() as c:
                j = self.job(c, jid, who, session)
                allow(j["state"] == "running")
                with (self.base / (jid + ".gz")).open("xb") as f:
                    f.write(blob)
                c.execute(
                    "UPDATE jobs SET state='completed',checksum=? WHERE id=?",
                    (checksum, jid),
                )
            telemetry.outcome(
                "partial"
                if result.get("summary", {}).get("status") == "partial"
                else "completed"
            )
        except Exception as exc:  # noqa: BLE001 - sanitize provider and database failures at the trust boundary
            telemetry.outcome("denied" if isinstance(exc, Denied) else "failed")
            message = (
                "access changed"
                if isinstance(exc, Denied)
                else "source or verification failed"
            )
            if type(exc) == ValueError and len(str(exc)) < 120:
                message = str(exc)
            with (self.base / "private-errors.log").open("a") as f:
                traceback.print_exc(file=f)
            with self.tx() as c:
                updated = c.execute(
                    "UPDATE jobs SET state='failed',error=? WHERE id=? AND state IN ('running','queued')",
                    (message, jid),
                )
                if telemetry.context() is not None and not updated.rowcount:
                    telemetry.outcome("already_terminal")

        finally:
            self._notify(jid)

    def query_plan(self, data, role):
        try:
            return Plan.model_validate(data)
        except ValidationError as exc:
            # Plan validation precedes the full role policy. Never reveal field
            # metadata to a restricted reader or echo the submitted plan.
            if (
                role in RESTRICTED["disclosure"]["creditRoles"]
                and isinstance(data, dict)
                and data.get("release") in self.domains(role)
                and (
                    data.get("source") not in credit_catalog.VIEWS
                    or data["release"] in self.rt.meta.get("credit_releases", [])
                )
            ):
                for error in exc.errors(include_input=False, include_url=False):
                    reason = error.get("ctx", {}).get("error")
                    if isinstance(reason, OperandError):
                        raise reason from None
            raise ValueError(
                "Invalid request. Check discovery and plan bindings."
            ) from None

    def submit(self, who, role, session, plan, idem, channel):
        if role.startswith("aggregate"):
            plan = summary_plan(plan)
        self.policy(plan, role)
        require(isinstance(idem, str) and 1 <= len(idem) <= 128, "idempotency key")
        args = (who, session, self.rt.version, idem)
        text = canonical(plan.model_dump())
        with self.tx() as c:
            self.current(c, who, role)
            if plan.parent_ticket:
                parent = self.job(c, plan.parent_ticket, who, session)
                prior = Plan.model_validate_json(parent["plan"])
                require(
                    parent["state"] == "completed" and prior.release == plan.release,
                    "invalid prior result",
                )
                if self.rt.meta.get("operational"):
                    from .operational import follow_up

                    saved = gzip.decompress(
                        (self.base / (parent["id"] + ".gz")).read_bytes()
                    )
                    require(
                        hashlib.sha256(saved).hexdigest() == parent["checksum"],
                        "prior report integrity",
                    )
                    detail = json.loads(saved)["summary"]
                    require(
                        detail.get("issued_version", self.rt.version)
                        == self.rt.version,
                        "historical edition required",
                    )
                    plan = follow_up(plan, prior, detail)
                    self.policy(plan, role)
                    text = canonical(plan.model_dump())
                c.execute(
                    "INSERT INTO actions VALUES(?,?,?,?,?,?,?)",
                    (
                        time.time(),
                        who,
                        session,
                        channel,
                        "follow-up",
                        parent["id"],
                        digest(
                            {
                                k: v
                                for k, v in plan.model_dump().items()
                                if prior.model_dump().get(k) != v
                            }
                        ),
                    ),
                )
            old = c.execute(
                "SELECT * FROM jobs WHERE owner=? AND session=? AND version=? AND idem=?",
                args,
            ).fetchone()
            if old:
                require(old["plan"] == text, "idempotency key already bound")
                telemetry.annotate(receipt_reused=True)
                return {"ticket": old["id"], "state": old["state"]}
            ticket = secrets.token_urlsafe(24)
            c.execute(
                "INSERT INTO jobs VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    ticket,
                    who,
                    role,
                    session,
                    self.rt.version,
                    idem,
                    text,
                    "queued",
                    0,
                    0,
                    int(time.time() + 7200),
                    "",
                    "",
                    channel,
                ),
            )
        parent = telemetry.context()
        if parent is None:
            self.pool.submit(self.worker, ticket, who, session)
        else:
            # Carry only the trace parent, never auth or business-time contextvars.
            submitted = time.monotonic()

            def run_job():
                with telemetry.span("report.execute", parent=parent):
                    telemetry.annotate(
                        queue_ms=round((time.monotonic() - submitted) * 1000, 3)
                    )
                    self.worker(ticket, who, session)

            self.pool.submit(run_job)
        return {"ticket": ticket, "state": "queued"}

    def disclosure(self, c, ids, measure, version):
        # Restricted roles may request one cleared additive quantity only.
        controls = RESTRICTED["disclosure"]
        audience = controls["audience"]
        members = set(ids)
        allow(len(members) >= max(5, controls["minimum"]))
        for raw, metric, v in c.execute(
            "SELECT cohort,measure,version FROM releases WHERE audience=?", (audience,)
        ):
            prev = set(json.loads(raw))
            if not (prev & members):
                continue
            allow(prev == members)
            if measure != metric or v != version:
                from .operational import clock, enabled

                allow(enabled())
                clearances = access_file()["refresh"]
                allow(
                    any(
                        a["audience"] == audience
                        and set(a["members"]) == members
                        and a["previous"] == metric
                        and a["next"] == measure
                        and a["version"] == version
                        and a["opens"] <= clock() <= a["expires"]
                        for a in clearances
                    )
                )
        c.execute(
            "INSERT INTO releases VALUES(?,?,?,?,?)",
            (audience, canonical(sorted(members)), measure, version, time.time()),
        )

    def call(self, headers, op, args, channel):
        who, role, session = self.authorize(headers)
        self.rt.check()
        require(isinstance(args, dict), "arguments")
        limited = role.startswith("aggregate")
        if op == "discover":
            controls = RESTRICTED["disclosure"]
            sources = ["groups"] if limited or role == "relationship" else sorted(FACTS)
            if role == "scenario":
                sources = controls["scenarioSources"]
            credit_releases = (
                [
                    r
                    for r in self.rt.meta.get("credit_releases", [])
                    if r in self.domains(role)
                ]
                if role in controls["creditRoles"]
                else []
            )
            if not credit_releases:
                sources = [s for s in sources if s not in credit_catalog.VIEWS]
            requested = args.get("source")
            if requested:
                allow(requested in sources)
            from .operational import clock, enabled, supported

            today = clock()[:10] if enabled() else MONTHS[-1]
            at = args.get("as_of") or today
            require(supported(at) and at <= today, "unsupported close")
            out = {
                "releases": self.domains(role),
                "populations": {n: self.rt.domain(n) for n in self.domains(role)},
                "months": sorted(set([d for d in MONTHS if d <= today] + [today])),
                **(
                    {
                        "business_date": today,
                        "business_time": clock(),
                        "can_monitor": role in ("analyst", "combined"),
                        "modes": ["current", "issued", "reconstructed", "restated"],
                    }
                    if enabled()
                    else {}
                ),
                "sources": sources,
                "credit_releases": credit_releases,
                "credit_views": credit_catalog.VIEWS if credit_releases else {},
                "credit_view_types": {
                    view: {k: field_type(view, k) for k in columns.split()}
                    for view, columns in credit_catalog.VIEWS.items()
                    if credit_releases and view in sources
                },
                "business_policy": (
                    {
                        "edition": P["id"] + "@" + credit_catalog.VERSION[:12],
                        "binding": credit_catalog.VERSION,
                        "basis": P["attribution"],
                        "measures": P["measures"],
                        "reports": P["reports"],
                        "rules": P["rules"],
                        "conditions": P["conditions"],
                        "effective": P["effective"],
                        "until": P["until"],
                        "recorded": P["recorded"],
                        "rating": P["rating"],
                        "gross": P["gross"],
                        "currency": P["currency"],
                    }
                    if credit_releases
                    else {}
                ),
                "release_id": self.rt.version,
                "operations": ["discover", "query", "status", "wait", "cancel", "page"]
                + (
                    []
                    if limited or role == "relationship"
                    else ["find", "explain", "total", "scenario"]
                    + ([] if role == "scenario" else ["assess"])
                ),
                "operators": sorted(OPS) if not limited else ["eq", "sum"],
                "measure_operators": (
                    ["sum"]
                    if limited
                    else [
                        "count",
                        "distinct",
                        "sum",
                        "min",
                        "max",
                        "avg",
                        "median",
                        "percentile",
                        "book_share",
                        "peer_share",
                    ]
                ),
                "versions": (
                    {"graph": self.rt.gid, "schema": self.rt.meta["catalog"]}
                    if not limited
                    else {}
                ),
            }
            if requested:
                cols = fields(requested)
                if limited:
                    cols = {
                        x[1:]
                        for x in controls["dimensions"]
                        + list(controls["select"].values())
                    }
                if role == "relationship":
                    cols = {x[1:] for x in controls["relationshipFields"]}
                if role == "scenario":
                    cols = {col for col in cols - DECISIONS if "utilization" not in col}
                out.update(
                    fields=sorted(cols),
                    field_types={k: field_type(requested, k) for k in sorted(cols)},
                    relations=(
                        {}
                        if limited or role == "relationship"
                        else {
                            k: v
                            for k, v in RELS.get(requested, {}).items()
                            if v != "limits" or role != "scenario"
                        }
                    ),
                    key=KEYS.get(
                        requested,
                        (
                            [credit_catalog.VIEWS[requested].split()[0]]
                            if requested in credit_catalog.VIEWS
                            else (
                                ["party"]
                                if requested == "groups"
                                else (
                                    ["party", "currency"]
                                    if requested == "movements"
                                    else ["facility", "branch"]
                                )
                            )
                        ),
                    ),
                    authority=SOURCE.get(requested, "semantic layer"),
                )
                if requested == "protection":
                    out["subject_scopes"] = {
                        "exact": "All relationships to the selected records.",
                        "provider": "Only guarantees provided by the selected legal parties.",
                    }
                if requested in controls["memberSources"] and role in {
                    "analyst",
                    "combined",
                }:
                    out["subject_scopes"] = {
                        "exact": "Only the selected legal parties, the default.",
                        "group_members": "Include all legal parties in selected worldwide groups, including the root.",
                    }
                out["definitions"] = {k: v for k, v in DEFINITIONS.items() if k in cols}
                out["relationship_meanings"] = {
                    k: v for k, v in RELATIONS.items() if k in out["relations"]
                }
                if limited:
                    out.pop("key")
                    out["aggregate_contract"] = aggregate_contract(at)
                    out["reference_date"] = at
                if not limited:
                    out.update(
                        classifications=self.rt.graph([]).reference(at),
                        reference_date=at,
                        grade_order=GRADES,
                        units="Native minor units by currency. Fields ending _usd use whole USD.",
                    )
        elif op == "operations":
            from . import operations
            from .operational import enabled

            name = args.get("release")
            allow(
                enabled()
                and role in ("analyst", "combined")
                and name in self.domains(role)
            )
            with self.tx() as c:
                self.current(c, who, role)
                jobs = operations.activity(c, who, session, role, self.rt.version, name)
            generation = self.rt.meta["releases"][name]["index"]
            out = operations.snapshot(name, generation, self.rt.gid, jobs)
        elif op == "find":
            allow(
                not limited
                and role != "relationship"
                and args.get("name") in self.domains(role)
            )
            out = self.rt.lookup(**args)
        elif op in ("issue", "issued", "documents"):
            from .operational import clock, enabled

            allow(enabled() and role in ("combined", "analyst"))
            with self.tx() as c:
                self.current(c, who, role)
                if op == "issue":
                    allow(who in access_file()["issuers"])
                    job = self.job(c, args["ticket"], who, session)
                    require(job["state"] == "completed", "completed report required")
                    blob = (self.base / (job["id"] + ".gz")).read_bytes()
                    content = gzip.decompress(blob)
                    require(
                        hashlib.sha256(content).hexdigest() == job["checksum"],
                        "corrupt result",
                    )
                    result = json.loads(content)
                    require(
                        result["summary"]["status"] == "complete"
                        and result["summary"]["reporting"] != "issued",
                        "complete report required",
                    )
                    issued = clock()
                    c.execute(
                        "INSERT OR IGNORE INTO publications VALUES(?,?,?,?,?,?,?)",
                        (
                            job["id"],
                            who,
                            role,
                            job["plan"],
                            blob,
                            issued,
                            job["version"],
                        ),
                    )
                    out = {
                        "document": job["id"],
                        "issued_at": c.execute(
                            "SELECT issued FROM publications WHERE id=?", (job["id"],)
                        ).fetchone()[0],
                    }
                elif op == "documents":
                    out = {
                        "documents": [
                            dict(
                                document=r["id"],
                                issued_at=r["issued"],
                                **{
                                    k: json.loads(r["plan"])[k]
                                    for k in (
                                        "source",
                                        "as_of",
                                        "release",
                                        "interpretation",
                                    )
                                },
                            )
                            for r in c.execute(
                                "SELECT id,plan,issued FROM publications WHERE role=? ORDER BY issued DESC",
                                (role,),
                            )
                        ]
                    }
                else:
                    saved = c.execute(
                        "SELECT * FROM publications WHERE id=? AND role=?",
                        (args["document"], role),
                    ).fetchone()
                    require(saved is not None, "no such issued report")
                    bound = Plan.model_validate_json(saved["plan"])
                    self.policy(bound, role)
                    result = json.loads(gzip.decompress(saved["document"]))
                    result["summary"].update(
                        reporting="issued",
                        issued_at=saved["issued"],
                        issued_version=saved["version"],
                    )
                    ticket = secrets.token_urlsafe(24)
                    raw = canonical(result).encode()
                    with (self.base / (ticket + ".gz")).open("xb") as file:
                        file.write(gzip.compress(raw))
                    c.execute(
                        "INSERT INTO jobs VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (
                            ticket,
                            who,
                            role,
                            session,
                            self.rt.version,
                            ticket,
                            saved["plan"],
                            "completed",
                            1,
                            1,
                            int(time.time() + 7200),
                            hashlib.sha256(raw).hexdigest(),
                            "",
                            channel,
                        ),
                    )
                    out = {"ticket": ticket, "state": "completed"}
        elif op == "query":
            out = self.submit(
                who,
                role,
                session,
                self.query_plan(args["plan"], role),
                args["idempotency_key"],
                channel,
            )
        else:
            lookup = op == "status" and any(
                k in args for k in ("receipt_key", "release_id", "plan_hash")
            )
            ticket = args.get("ticket", "")
            with self.tx() as c:
                if lookup:
                    # A lost acknowledgement must never admit a second job.
                    key = args.get("receipt_key")
                    allow(
                        not ticket
                        and isinstance(key, str)
                        and 1 <= len(key) <= 128
                        and args.get("release_id") == self.rt.version
                    )
                    row = c.execute(
                        "SELECT id,plan FROM jobs WHERE owner=? AND session=? "
                        "AND version=? AND idem=? AND role=? AND channel=?",
                        (who, session, self.rt.version, key, role, channel),
                    ).fetchone()
                    allow(
                        row is not None
                        and bool(row["plan"])
                        and digest(json.loads(row["plan"])) == args.get("plan_hash")
                    )
                    ticket = row["id"]
                j = self.job(c, ticket, who, session)
                if op in ("status", "wait"):
                    if op == "wait":
                        require(
                            j["state"] not in ("queued", "running"), "job interrupted"
                        )
                    out = {"state": j["state"], "expires": j["expiration"]}
                    if lookup:
                        out["ticket"] = ticket
                    if not limited and role != "relationship":
                        out.update(
                            verified=j["done"],
                            partitions=j["n"],
                            error=j["error"] or None,
                        )
                elif op == "cancel":
                    state = j["state"]
                    if state in ("queued", "running"):
                        c.execute(
                            "UPDATE jobs SET state='cancelled' WHERE id=?", (ticket,)
                        )
                        state = "cancelled"
                    out = {"state": state}
                else:
                    require(j["state"] == "completed", "result not ready")
                    allow(not limited or op == "page")
                    allow(role != "relationship" or op == "page")
                    plan = Plan.model_validate_json(j["plan"])
                    data = gzip.decompress((self.base / (ticket + ".gz")).read_bytes())
                    require(
                        hashlib.sha256(data).hexdigest() == j["checksum"],
                        "result verification",
                    )
                    result = json.loads(data)
                    rows = result["rows"]
                    if op in ("page", "explain", "scenario", "assess"):
                        for item in rows:
                            if "_scope" in item:
                                item["_scope"]["_credit"] = (
                                    plan.release
                                    in self.rt.meta.get("credit_releases", [])
                                )
                    page = args.get("cursor")
                    start = 0
                    if page:
                        cur = c.execute(
                            "SELECT position FROM pages WHERE id=? AND job=? AND checksum=?",
                            (page, ticket, j["checksum"]),
                        ).fetchone()
                        allow(cur is not None)
                        start = cur[0]
                    shown = rows[start : start + plan.page_size]
                    if op == "page":
                        if limited:
                            allow(
                                len(rows) == 1
                                and result["summary"]["status"] == "complete"
                                and rows[0]["gross"] is not None
                            )
                            self.disclosure(
                                c,
                                [r[2] for r in rows[0]["_lineage"]],
                                digest([rows[0]["gross"], plan.as_of]),
                                self.rt.version,
                            )
                            out = {"rows": [public(rows[0])], "as_of": plan.as_of}
                        else:
                            if role == "relationship":
                                allow(
                                    len(rows) == 1
                                    and rows[0]["_ref"][2] == plan.subjects[0]
                                )
                            nxt = None
                            if start + len(shown) < len(rows):
                                nxt = secrets.token_urlsafe(24)
                                c.execute(
                                    "INSERT INTO pages VALUES(?,?,?,?)",
                                    (nxt, ticket, start + len(shown), j["checksum"]),
                                )
                            out = {
                                "summary": (
                                    result["summary"]
                                    if role != "relationship"
                                    else {"status": result["summary"]["status"]}
                                ),
                                "plan": plan.model_dump(),
                                "total": len(rows),
                                "offset": start,
                                "rows": [displayed(v, plan) for v in shown],
                                "next": nxt,
                            }
                    elif op == "total":
                        require(args["scope"] in ("all", "page"), "choose all or page")
                        selected = rows if args["scope"] == "all" else shown
                        field = args["field"]
                        require(
                            plan.select.get(field)
                            in (
                                "$gross_usd",
                                "$drawn_usd",
                                "$undrawn_usd",
                                "$known_usd",
                            )
                            and plan.source
                            in ("groups", "parties", "lines", "trades", "sureties")
                            and not plan.measures,
                            "select an additive measure or submit a new plan",
                        )
                        out = {
                            "unit": "USD",
                            "scope": args["scope"],
                            "rows": len(selected),
                            "value": total("sum", [r[field] for r in selected]),
                            "coverage": result["summary"]["status"],
                        }
                    else:
                        index = args.get("index", 0)
                        require(
                            type(index) == int and 0 <= index < len(shown),
                            "select a displayed row",
                        )
                        r = shown[index]
                        if op == "explain":
                            start = args.get("evidence_offset", 0)
                            lineage = r.get("_lineage", [])
                            require(
                                type(start) == int and 0 <= start <= len(lineage),
                                "invalid evidence page",
                            )
                            out = {
                                "next_evidence_offset": (
                                    start + 100 if start + 100 < len(lineage) else None
                                ),
                                "plan": plan.model_dump(),
                                "result": displayed(r, plan),
                                "source_keys": r["_ref"][1:] if r.get("_ref") else None,
                                "support": r.get("_evidence", {}),
                                "coverage": result["summary"],
                                "contributions": r.get(
                                    "_count", len(r.get("_lineage", []))
                                ),
                                "additional_contributions": max(
                                    0, len(lineage) - start - 100
                                ),
                                "lineage": [
                                    v[1:] for v in lineage[start : start + 100]
                                ],
                            }
                            if role == "scenario":
                                out["support"].pop("limits", None)
                        elif op in ("scenario", "assess"):
                            allow(op != "assess" or role != "scenario")
                            require(
                                "_scope" in r, "requires a selected customer or group"
                            )
                            out = scenario(
                                r["_scope"],
                                args.get("reduce_undrawn_pct", 0),
                                op == "assess",
                            )
                        else:
                            raise ValueError("unsupported operation")
        if op == "cancel":
            self._notify(ticket)
        with self.tx() as c:
            self.current(c, who, role)
            c.execute(
                "INSERT INTO actions VALUES(?,?,?,?,?,?,?)",
                (
                    time.time(),
                    who,
                    session,
                    channel,
                    op,
                    args.get("ticket") or out.get("ticket"),
                    digest(out),
                ),
            )
        return out
