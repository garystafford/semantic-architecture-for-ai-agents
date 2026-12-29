"""Opt-in, metadata-only tracing. Never use trace state for access or job control."""

import logging
import os
import re
import secrets
import time
from collections import OrderedDict
from contextlib import contextmanager, suppress
from contextvars import ContextVar
from pathlib import Path

log = logging.getLogger(__name__)
_backend = None
_current = ContextVar("harbor_span", default=None)
_SYSTEMS = {"core", "kyc", "lending", "risk", "trading"}
_OPERATIONS = frozenset(
    [
        "ask",
        "discover",
        "find",
        "query",
        "wait",
        "status",
        "page",
        "cancel",
        "explain",
        "total",
        "assess",
        "scenario",
        "issued",
        "documents",
        "issue",
    ]
)
_FAILURES = {"error", "failed", "denied", "unconfirmed", "unavailable", "incomplete"}


def configure(service):
    global _backend
    if os.getenv("HARBOR_TRACING") != "1" or _backend is not None:
        return
    try:
        from ._phoenix import Backend, PhoenixExporter

        key = Path("/run/secrets/phoenix.key").read_text().strip()
        if not key or not key.isascii() or not key.isprintable():
            raise ValueError
        _backend = Backend(service, PhoenixExporter(key))
    except Exception:  # noqa: BLE001 - tracing failures must never affect a report or expose exception text
        log.warning("Phoenix tracing unavailable, continuing without export")


def shutdown():
    global _backend
    backend, _backend = _backend, None
    if backend:
        with suppress(Exception):
            backend.close()


def operation(op):
    return op if isinstance(op, str) and op in _OPERATIONS else "other"


def annotate(**attributes):
    active = _current.get()
    if active:
        with suppress(Exception):
            active.handle.set_attributes(
                {"harbor." + k: v for k, v in attributes.items()}
            )


class Observation:
    def __init__(self, backend, handle):
        self.backend = backend
        self.handle = handle
        self.context = backend.context(handle)
        self.failed = False
        self.reads = {}

    def outcome(self, value):
        self.failed = value in _FAILURES
        annotate(outcome=value)

    def result(self, result):
        if not isinstance(result, dict):
            return
        if result.get("unconfirmed"):
            self.outcome("unconfirmed")
        elif result.get("state") in ("failed", "cancelled"):
            self.outcome(result["state"])
        elif result.get("error") in ("Access denied", "Report outside this workspace"):
            self.outcome("denied")
        elif result.get("error"):
            self.outcome("error")
        elif "clarification" in result:
            self.outcome("clarification")
        elif result.get("state") in (
            "queued",
            "running",
            "completed",
        ):
            self.outcome(result["state"])
        elif (
            isinstance(result.get("summary"), dict)
            and result["summary"].get("status") == "partial"
        ):
            self.outcome("partial")
        else:
            self.outcome("ok")
        if result.get("recovered"):
            annotate(recovered=True)

    def finish(self):
        for key, (calls, elapsed, errors) in self.reads.items():
            annotate(
                **{
                    key + ".calls": calls,
                    key + ".ms": round(elapsed * 1000, 3),
                    key + ".errors": errors,
                }
            )
        self.backend.finish(self.handle, self.failed)


def outcome(value):
    if active := _current.get():
        active.outcome(value)


def result(value):
    if active := _current.get():
        with suppress(Exception):
            active.result(value)


def model(name, response=None):
    if active := _current.get():
        with suppress(Exception):
            attrs = {"llm.provider": "openai", "llm.system": "openai"}
            if re.fullmatch(r"(?:gpt|o[0-9])[a-z0-9._-]{0,59}", name):
                attrs["llm.model_name"] = name
            usage = getattr(response, "usage", None)
            for src, dst in (
                ("input", "prompt"),
                ("output", "completion"),
                ("total", "total"),
            ):
                count = getattr(usage, src + "_tokens", None)
                if type(count) is int and count >= 0:
                    attrs["llm.token_count." + dst] = count
            active.handle.set_attributes(attrs)


def context():
    active = _current.get()
    return active.context if active else None


def headers():
    if active := _current.get():
        with suppress(Exception):
            return active.backend.inject(active.context)
    return {}


@contextmanager
def span(name, kind="CHAIN", *, parent=None, root=False, link=None):
    """Only explicit request roots and their descendants. No automatic exception text."""
    active = None
    if _backend and (root or parent is not None or context() is not None):
        try:
            if not root and parent is None:
                parent = context()
            handle = _backend.start(name, kind, parent, link)
            active = Observation(_backend, handle)
        except Exception:  # noqa: BLE001 - tracing failures must never affect a report or expose exception text
            log.warning("Phoenix span unavailable")
    token = _current.set(active)
    try:
        yield active
    except BaseException:
        if active:
            active.failed = True
        raise
    finally:
        if active:
            with suppress(Exception):
                active.finish()
        _current.reset(token)


@contextmanager
def incoming(request_headers, op, channel):
    parent = None
    if _backend:
        with suppress(Exception):
            parent = _backend.extract(request_headers)
    if parent is None:
        yield
        return
    with span("semantic." + operation(op), parent=parent):
        annotate(channel=channel)
        yield


@contextmanager
def tool(op, channel):
    name = operation(op)
    with span("tool." + name, "TOOL") as active:
        if active:
            with suppress(Exception):
                active.handle.set_attribute("tool.name", name)
            annotate(channel=channel if channel in ("REST", "MCP") else "other")
        yield


@contextmanager
def read(stage, source):
    """Aggregate actual calls on the nearest stage, including failures."""
    active = _current.get()
    if not active or source not in _SYSTEMS | {"fuseki"}:
        yield
        return
    counters = active.reads.setdefault(f"{stage}.{source}", [0, 0.0, 0])
    start = time.monotonic()
    counters[0] += 1
    try:
        yield
    except BaseException:
        counters[2] += 1
        raise
    finally:
        counters[1] += time.monotonic() - start


class Sessions:
    """Process-local correlation only. Never send browser session values or tickets."""

    def __init__(self):
        self.entries = OrderedDict()

    def _remember(self, key, value, now):
        self.entries[key] = (now + 1800, value)
        self.entries.move_to_end(key)
        while len(self.entries) > 4096:
            self.entries.popitem(last=False)

    @contextmanager
    def request(self, interaction, channel, op, args):
        if not _backend or operation(op) == "other":
            yield lambda _: None
            return
        now = time.monotonic()
        while self.entries and next(iter(self.entries.values()))[0] <= now:
            self.entries.popitem(last=False)
        key = (interaction, None)
        sid = self.entries.get(key, (None, None))[1] or secrets.token_hex(16)
        self._remember(key, sid, now)
        ticket = args.get("ticket") if isinstance(args, dict) else None
        previous = (
            self.entries.get((sid, ticket))
            if isinstance(ticket, str) and ticket
            else None
        )
        prior = previous[1] if previous else None
        name = "analyst.ask" if op == "ask" else "report." + op
        with span(
            name,
            "AGENT" if op == "ask" else "CHAIN",
            root=True,
            link=prior["link"] if prior else None,
        ) as active:
            if active:
                with suppress(Exception):
                    active.handle.set_attribute("session.id", sid)
                    annotate(channel=channel if channel in ("REST", "MCP") else "other")
                    if prior:
                        annotate(related_report=prior["ref"])
                    elif ticket:
                        annotate(unlinked=True)

            def complete(out):
                if not active or not isinstance(out, dict):
                    return
                result(out)
                with suppress(Exception):
                    new = out.get("ticket")
                    if isinstance(new, str) and new:
                        ref = self.entries.get((sid, new))
                        if not ref:
                            item = {
                                "ref": secrets.token_hex(12),
                                "link": active.handle.get_span_context(),
                                "start": now,
                                "delivered": False,
                            }
                            self._remember((sid, new), item, time.monotonic())
                        else:
                            item = ref[1]
                        annotate(report=item["ref"])
                    if (
                        prior
                        and op == "page"
                        and "rows" in out
                        and not prior["delivered"]
                    ):
                        prior["delivered"] = True
                        annotate(
                            first_page_ms=round(
                                (time.monotonic() - prior["start"]) * 1000, 3
                            )
                        )

            yield complete
