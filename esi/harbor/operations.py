"""Authorization, evidence and short-lived analysis capabilities for both transports."""

import json
import os
import re
import secrets
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from ..agent import project
from ..semantic import node
from .contracts import MEASURE, registry
from .finance import Engine
from .full import FullPortfolio
from .full_source import FULL
from .graph import Fuseki
from .portfolio import SEGMENT, Portfolio
from .release import implementation
from .source import BASE, DAY, HERE, canonical, digest, sha, verify_bank


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Find(Input):
    query: str = Field(min_length=1, max_length=150)


class Analyze(Input):
    group_id: str = Field(min_length=1, max_length=160)
    collateral_haircut_pct: int = Field(ge=0, le=100, default=0)


class Project(Input):
    analysis_ref: str
    additional_usd: int = Field(ge=0, le=10**12)
    proposed_limit_usd: int | None = Field(default=None, gt=0, le=10**12)


class PortfolioRequest(Input):
    as_of: str = DAY
    segment: str = SEGMENT


class Denied(Exception):
    pass


class Unavailable(Exception):
    pass


def require(ok):
    if not ok:
        raise Denied()


def token():
    return secrets.token_urlsafe(24)


def summary(report, ref):
    measure = report.get("exposure_usd")
    # A subtotal could reveal a restricted subset.
    return {
        "total_usd": measure[MEASURE] if measure else None,
        "status": report["status"],
        "evidence_ref": ref,
    }


class Runtime:
    def __init__(self, *, candidate=False):
        base = Path(os.environ.get("HARBOR_RELEASE_DIR", "/"))
        self.state = base / "state"
        self.tokens = base / "tokens.json"
        self.audit = Path("/audit")
        self.folder = base / "bank"
        self.index = base / "inventory.sqlite"
        self.pointer_path = self.state / ("candidate" if candidate else "current")
        self.pointer = json.loads(self.pointer_path.read_text())
        self.key = self.pointer["id"]
        value = json.loads((self.state / (self.key + ".json")).read_text())
        extract = value["extract"]
        if (
            digest(value) != self.key
            or extract["sources"] != BASE
            or value["implementation"] != implementation()
            or value["registry"] != registry()
            or sha(self.index) != extract["inventory"]
        ):
            raise RuntimeError("Mismatched build")
        verify_bank(self.folder)
        self.stamps = self.files()
        self.graph = Fuseki(
            value["graph"], Path("/run/secrets/graph").read_text().strip()
        )
        self.portfolio = None
        if "portfolio" in value:
            cls = (
                FullPortfolio
                if value["portfolio"]["definition"]["snapshot"] == FULL
                else Portfolio
            )
            self.portfolio = cls(
                base / "book",
                value["portfolio"],
                Path("/run/secrets/graph").read_text().strip(),
            )
        self.engine = Engine(self.graph, self.folder, self.index, extract["unbounded"])
        self.service = Path("/run/secrets/service").read_text().strip()
        self.grants = json.loads((HERE / "grants.json").read_text())

    def files(self):
        return [
            (s.st_ino, s.st_size, s.st_mtime_ns)
            for s in (
                path.stat()
                for path in [self.index, *[self.folder / name for name in BASE["bank"]]]
            )
        ]

    def current(self):
        if (
            self.pointer != json.loads(self.pointer_path.read_text())
            or (self.state / (self.key + ".revoked")).exists()
            or self.files() != self.stamps
        ):
            raise Unavailable()

    def authenticate(self, headers):
        require(
            len(self.service) >= 32
            and secrets.compare_digest(headers.get("x-service-key", ""), self.service)
        )
        auth = headers.get("authorization", "")
        users = json.loads(getattr(self, "tokens", Path("/tokens.json")).read_text())
        matches = [
            k
            for k, v in users.items()
            if len(v) >= 32 and secrets.compare_digest(auth, "Bearer " + v)
        ]
        require(len(matches) == 1 and matches[0] in self.grants)
        who = matches[0]
        grant = self.grants[who]
        require(
            not (self.state / (who + ".denied")).exists() and grant["role"] != "denied"
        )
        interaction = headers.get("x-interaction", "")
        require(re.fullmatch(r"[a-zA-Z0-9_-]{20,96}", interaction))
        self.current()
        # Replacing or removing a denial marker also changes the parent directory.
        # A regrant must never make a previously issued reference usable again.
        return who, interaction, {**grant, "generation": self.state.stat().st_mtime_ns}


class Operations:
    def __init__(self, runtime, clock=time.monotonic):
        self.rt = runtime
        self.clock = clock
        self.sessions = {}
        self.lock = threading.RLock()

    def event(self, operation, transport):
        return {
            "request": token(),
            "at": datetime.now(timezone.utc).isoformat(),
            "operation": operation,
            "transport": transport,
            "release": self.rt.key,
            "outcome": "denied",
        }

    def record(self, event):
        with (self.rt.audit / (event["request"] + ".json")).open("x") as stream:
            stream.write(canonical(event))

    def authorize_mcp(self, headers):
        # No body, client-provided identity or token enters an unauthenticated log.
        try:
            self.rt.authenticate(headers)
        except Denied:
            self.record(self.event("authenticate", "MCP"))
            raise
        except Exception:
            self.record({**self.event("authenticate", "MCP"), "outcome": "unavailable"})
            raise

    def call(self, headers, operation, params, *, transport="REST"):
        event = self.event(operation, transport)
        ref = event["request"]
        try:
            who, interaction, grant = self.rt.authenticate(headers)
            event.update(caller=who, interaction=interaction, grant=grant)
            with self.lock:
                result = self.dispatch(
                    who, interaction, grant, operation, params, ref, event
                )
                require((who, interaction, grant) == self.rt.authenticate(headers))
                if operation not in {"review", "analyze_portfolio"}:
                    require(self.sessions[(who, interaction)]["until"] > self.clock())
            # Keep review access logs separate from the detailed decision.
            event.update(outcome="permitted")
            if operation != "review":
                event["output"] = result
            return result
        except Denied:
            raise
        except ValidationError:
            event.update(outcome="invalid_request")
            raise ValueError("Invalid request") from None
        except ValueError as exc:
            event.update(outcome="invalid_evidence", reason=str(exc)[:200])
            raise
        except Exception as exc:  # noqa: BLE001 - record class only
            event.update(outcome="unavailable", reason=type(exc).__name__)
            raise Unavailable() from None
        finally:
            self.record(event)

    def dispatch(self, who, interaction, grant, op, params, ref, event):
        roots = grant["roots"]
        role = grant["role"]
        if op == "analyze_portfolio":
            require(
                role == "portfolio"
                and grant.get("compute")
                and grant.get("whole_book")
                and grant.get("disclose_portfolio")
                and getattr(self.rt, "portfolio", None)
            )
            args = PortfolioRequest(**params)
            require(args.as_of == DAY and args.segment == SEGMENT)
            event["parameters"] = args.model_dump()
            result = self.rt.portfolio.analyze(event)
            return {**result, "release": self.rt.key, "evidence_ref": ref}
        if op == "review":
            require(
                role == "reviewer" and re.fullmatch("[A-Za-z0-9_-]{32}", params["ref"])
            )
            path = self.rt.audit / (params["ref"] + ".json")
            require(path.is_file())
            prior = json.loads(path.read_text())
            require(
                prior["operation"] == "analyze_exposure"
                and prior["outcome"] == "permitted"
                and prior.get("root") in roots
                and prior["release"] == self.rt.key
            )
            event.update(root=prior["root"], reviewed=prior["request"])
            return prior
        require(grant["compute"] and role in ("analyst", "aggregate") and roots)
        aggregate = role == "aggregate"
        now = self.clock()
        self.sessions = {k: v for k, v in self.sessions.items() if v["until"] > now}
        key = (who, interaction)
        bound = (self.rt.key, digest(grant))
        if op in ("access", "find_entities"):
            require(len(self.sessions) < 4096 or key in self.sessions)
            self.sessions.setdefault(
                key,
                {
                    "until": now + 600,
                    "bound": bound,
                    "found": {},
                    "reports": {},
                    "outputs": {},
                },
            )
        session = self.sessions.get(key)
        require(session and session["bound"] == bound)
        if op == "access":
            return {
                "role": role,
                "project": grant["project"],
                "release": self.rt.key,
                "as_of": DAY,
            }
        if op == "confirm":
            require(params["ref"] in session["outputs"])
            root, output, checks = session["outputs"][params["ref"]]
            event.update(root=root, confirmed=params["ref"])
            self.rt.engine.recheck(checks, event)
            return output
        if op == "find_entities":
            q = Find(**params).query.strip()
            require(
                q and (not aggregate or (len(roots) == 1 and q == "authorized group"))
            )
            event["query"] = q
            matches = self.rt.engine.lookup(roots, "" if aggregate else q, event)
            result = []
            for row in matches:
                root = row["_id"]
                require(root in roots)
                ident = token() if aggregate else str(node("entity", root))
                session["found"][ident] = root
                result.append(
                    {"entity_id": ident}
                    if aggregate
                    else {
                        "entity_id": ident,
                        "name": row["legal_name"],
                        "country": row["jurisdiction"],
                    }
                )
            return result
        if op == "analyze_exposure":
            args = Analyze(**params)
            root = session["found"].get(args.group_id)
            require(
                root in roots and (not aggregate or args.collateral_haircut_pct == 0)
            )
            event.update(
                root=root, haircut=args.collateral_haircut_pct, measure=MEASURE
            )
            session["reports"] = {
                k: v for k, v in session["reports"].items() if v[0] != root
            }
            session["outputs"] = {
                k: v for k, v in session["outputs"].items() if v[0] != root
            }
            report = self.rt.engine.analyze(root, args.collateral_haircut_pct, event)
            output = (
                summary(report, ref) if aggregate else {**report, "analysis_ref": ref}
            )
            checks = [
                (row["table"], row["field"], row["keys"])
                for kind in ("native", "version_checks")
                for row in event.get(kind, [])
            ]
            session["outputs"][ref] = (root, output, checks)
            if (
                not aggregate
                and report["status"] == "resolved_scope"
                and grant["project"]
            ):
                session["reports"][ref] = (root, report)
            return output
        if op == "project_credit":
            require(not aggregate and grant["project"])
            args = Project(**params)
            require(args.analysis_ref in session["reports"])
            root, report = session["reports"][args.analysis_ref]
            require(root in roots)
            event.update(root=root, scenario=args.model_dump())
            self.rt.engine.recheck(session["outputs"][args.analysis_ref][2], event)
            return project(report, args.additional_usd, args.proposed_limit_usd)
        raise Denied()
