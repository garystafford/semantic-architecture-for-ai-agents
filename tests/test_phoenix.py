"""In-memory Phoenix contract tests. No Docker daemon, hosted inference or bank required."""

import asyncio
import json
import threading
from types import SimpleNamespace

import httpx
import openai
import pytest
from opentelemetry.exporter.otlp.proto.common.trace_encoder import encode_spans
from opentelemetry.sdk.trace.export import SpanExportResult
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from demo import analyst
from harbor import telemetry as t
from harbor._phoenix import Backend, PhoenixExporter
from harbor.api import create_app
from tests.test_harbor import make_service, plan

CANARY = "hidden_record_152983"


@pytest.fixture
def traces(monkeypatch):
    exporter = InMemorySpanExporter()
    backend = Backend("analyst", exporter)
    monkeypatch.setattr(t, "_backend", backend)

    def flush():
        backend.provider.force_flush()
        return exporter.get_finished_spans()

    yield flush
    t.shutdown()


@pytest.mark.parametrize("channel", ["REST", "MCP"])
@pytest.mark.parametrize("enabled", [True, False])
def test_ask_to_delivery(tmp_path, monkeypatch, channel, enabled):
    """Exercise both ASGI apps and the real SDK via local mock transports."""
    svc, _, headers = make_service(tmp_path)
    svc.rt.meta["catalog"] = "fixture"
    svc.rt.gid = "fixture"
    svc.rt.graph = lambda audit: SimpleNamespace(reference=lambda day: {})
    svc.rt.http = SimpleNamespace(close=lambda: None)
    runs, calls = [], []

    def report(bound, progress):
        runs.append(bound)
        progress(1, 1)
        return {
            "rows": [{"gross_usd": 8, "limit_usd": 12}],
            "summary": {"status": "complete"},
        }

    svc.rt.run = report
    secret = tmp_path / "secrets"
    secret.mkdir()
    (secret / "user-analyst").write_text(headers["authorization"][7:])
    monkeypatch.setenv("HC16_HOME", str(tmp_path))
    monkeypatch.setenv("HC16_PAID_ENABLED", "1")
    monkeypatch.setenv("HC16_PROVIDER", "openai")
    monkeypatch.setenv("HC16_OPENAI_MODEL", "gpt-test")
    monkeypatch.setattr(analyst, "api_key", lambda: CANARY)
    monkeypatch.setattr(analyst, "SERVICE", "http://testserver")
    sdk = openai.AsyncOpenAI
    client = httpx.AsyncClient
    semantic = create_app(svc)
    browser = analyst.app_for("analyst", 8998)
    exporter = InMemorySpanExporter()
    if enabled:
        monkeypatch.setattr(t, "_backend", Backend("analyst", exporter))

    def respond(request):
        assert "traceparent" not in request.headers
        calls.append(json.loads(request.content))
        return httpx.Response(
            200,
            json={
                "id": CANARY,
                "object": "response",
                "status": "completed",
                "model": "gpt-test",
                "output": [
                    {
                        "type": "message",
                        "role": "assistant",
                        "content": [
                            {
                                "type": "output_text",
                                "text": '{"choice":"group records without sorting"}',
                                "annotations": [],
                            }
                        ],
                    }
                ],
                "usage": {"input_tokens": 13, "output_tokens": 3, "total_tokens": 16},
            },
        )

    monkeypatch.setattr(
        openai,
        "AsyncOpenAI",
        lambda **kw: sdk(
            **kw, http_client=client(transport=httpx.MockTransport(respond))
        ),
    )
    monkeypatch.setattr(
        analyst,
        "httpx",
        SimpleNamespace(
            AsyncClient=lambda **kw: client(
                transport=httpx.ASGITransport(app=semantic), **kw
            ),
            HTTPStatusError=httpx.HTTPStatusError,
        ),
    )
    origin = "http://127.0.0.1:8998"

    async def exercise():
        async with (
            semantic.router.lifespan_context(semantic),
            client(
                transport=httpx.ASGITransport(app=browser),
                base_url=origin,
                headers={
                    "origin": origin,
                    "traceparent": "00-" + "a" * 32 + "-" + "b" * 16 + "-01",
                },
            ) as web,
        ):

            async def invoke(op, **args):
                response = await web.post(
                    "/call",
                    json={
                        "session": CANARY,
                        "op": op,
                        "args": args,
                        "channel": channel,
                    },
                )
                return response.json()

            submitted = await invoke(
                "ask",
                question="Show group gross exposure and limit " + CANARY,
                release="h16demo",
                day=plan().as_of,
            )
            assert submitted.get("ticket"), submitted
            ticket = submitted["ticket"]
            assert (await invoke("wait", ticket=ticket))["state"] == "completed"
            assert (await invoke("page", ticket=ticket))["rows"] == [
                {"gross_usd": 8, "limit_usd": 12}
            ]
            return ticket

    ticket = asyncio.run(exercise())
    assert len(calls) == len(runs) == 1
    assert runs[0].source == "groups"
    audit = [json.loads(p.read_text()) for p in (tmp_path / "host").glob("*.json")]
    assert sorted(a["action"] for a in audit) == ["ask", "page", "wait"]
    record = next(a for a in audit if a["action"] == "ask")
    assert CANARY in record["request"]["question"]
    assert [s["operation"] for s in record["trace"]] == [
        "discover",
        "discover",
        "query",
    ]
    spans = exporter.get_finished_spans()
    if not enabled:
        assert not spans
        return

    def single(name):
        (found,) = [s for s in spans if s.name == name]
        return found

    root = single("analyst.ask")
    assert root.parent is None and root.context.trace_id != int("a" * 32, 16)
    assert root.attributes["openinference.span.kind"] == "AGENT"
    assert single("openai.responses").attributes["llm.token_count.total"] == 16
    assert (
        single("openai.responses").parent.span_id
        == single("planner.select").context.span_id
    )
    assert (
        single("semantic.query").parent.span_id == single("tool.query").context.span_id
    )
    job = single("report.execute")
    assert job.context.trace_id == root.context.trace_id
    assert job.parent.span_id == single("semantic.query").context.span_id
    assert job.attributes["harbor.outcome"] == "completed"
    assert single("semantic.wait").attributes["harbor.channel"] == channel
    for op in ("wait", "page"):
        other = single("report." + op)
        assert other.links[0].context.span_id == root.context.span_id
        assert other.attributes["session.id"] == root.attributes["session.id"]
        assert (
            other.attributes["harbor.related_report"]
            == root.attributes["harbor.report"]
        )
    assert single("report.page").attributes["harbor.first_page_ms"] >= 0
    encoded = encode_spans(spans).SerializeToString()
    for secret in [
        CANARY,
        ticket,
        headers["authorization"],
        "group records without sorting",
        "Show group gross",
        "gross_usd",
        "developer",
        "idempotency_key",
    ]:
        assert secret.encode() not in encoded


def test_scoped_links_and_expiry(traces, monkeypatch):
    sessions = t.Sessions()

    async def submit(interaction):
        with sessions.request(interaction, "REST", "query", {}) as done:
            await asyncio.sleep(0)
            done({"ticket": CANARY, "state": "queued"})
        with sessions.request(interaction, "REST", "wait", {"ticket": CANARY}) as done:
            done({"state": "cancelled"})

    async def both():
        await asyncio.gather(submit("one"), submit("two"))

    asyncio.run(both())
    monkeypatch.setattr(t, "time", SimpleNamespace(monotonic=lambda: 10**12))
    with sessions.request("one", "REST", "page", {"ticket": CANARY}) as done:
        done({"error": "Access denied"})
    spans = traces()
    roots = {s.attributes["session.id"]: s for s in spans if s.name == "report.query"}
    assert len(roots) == 2
    for s in spans:
        if s.name == "report.wait":
            assert s.links[0].context == roots[s.attributes["session.id"]].context
        assert s.attributes["openinference.span.kind"] == "CHAIN"
    assert spans[-1].attributes["harbor.unlinked"] and not spans[-1].links
    assert spans[-1].attributes["harbor.outcome"] == "denied"


def test_read_summaries_and_error_privacy(traces):
    with pytest.raises(RuntimeError), t.span("report.execute", root=True):
        for _ in range(3):
            with t.read("native", "core"):
                pass
        with t.read("journal", "core"):
            pass
        with t.read("graph", "fuseki"):
            raise RuntimeError(CANARY)
    (s,) = traces()
    assert s.attributes["harbor.native.core.calls"] == 3
    assert s.attributes["harbor.journal.core.calls"] == 1
    assert s.attributes["harbor.graph.fuseki.errors"] == 1
    assert s.status.status_code.name == "ERROR" and not s.events
    assert CANARY.encode() not in encode_spans([s]).SerializeToString()


def test_exporter_unavailable_and_redirect(traces, caplog):
    with t.span("analyst.ask", root=True):
        pass
    exporter = PhoenixExporter(CANARY)
    attempts = []

    def receive(request):
        attempts.append(str(request.url))
        assert request.headers["authorization"] == "Bearer " + CANARY
        if len(attempts) == 1:
            raise httpx.ConnectError(CANARY)
        return httpx.Response(
            307, headers={"Location": "https://invalid.example/"}, text=CANARY
        )

    exporter.client.close()
    exporter.client = httpx.Client(
        transport=httpx.MockTransport(receive),
        headers={"Authorization": "Bearer " + CANARY},
    )
    for _ in range(2):
        assert exporter.export(traces()) == SpanExportResult.FAILURE
    exporter.shutdown()
    assert attempts == ["http://phoenix:6006/v1/traces"] * 2
    assert CANARY not in caplog.text


def test_bounded_queue(monkeypatch, caplog):
    release = threading.Event()
    started = threading.Event()

    class Slow(InMemorySpanExporter):
        def export(self, spans):
            started.set()
            release.wait(5)
            return super().export(spans)

    exporter = Slow()
    backend = Backend("semantic", exporter)
    monkeypatch.setattr(t, "_backend", backend)
    try:
        for _ in range(128):
            with t.span("report.execute", root=True):
                pass
        assert started.wait(2)
        for _ in range(2050):
            with t.span("report.execute", root=True):
                pass
        assert "Queue full" in caplog.text
    finally:
        release.set()
        t.shutdown()
    assert len(exporter.get_finished_spans()) == 128 + 2048


@pytest.mark.parametrize(
    "out,expected",
    [
        ({"error": CANARY, "state": "failed"}, "failed"),
        ({"error": "Report outside this workspace"}, "denied"),
        ({"clarification": CANARY}, "clarification"),
        ({"state": "cancelled"}, "cancelled"),
        ({"error": CANARY, "unconfirmed": True}, "unconfirmed"),
    ],
)
def test_safe_outcomes(traces, out, expected):
    with t.span("report.wait", root=True):
        t.result(out)
    (span,) = traces()
    assert span.attributes["harbor.outcome"] == expected
    assert CANARY.encode() not in encode_spans([span]).SerializeToString()


def test_exhausted_planner_traces_only_actual_repairs(traces):
    calls = []

    async def generate(messages):
        calls.append(len(messages))
        return "invalid " + str(len(calls))

    class Bank:
        async def call(self, op):
            assert op == "discover"
            return {
                "releases": ["h16demo"],
                "months": [plan().as_of],
                "sources": [],
                "operations": ["query"],
            }

    with t.span("analyst.ask", "AGENT", root=True):
        out, _ = asyncio.run(
            analyst.ask(Bank(), CANARY, "h16demo", plan().as_of, generate_fn=generate)
        )
        t.result(out)
    spans = traces()
    assert "error" in out and len(calls) == 5
    assert spans[-1].attributes["harbor.exhausted"]
    assert [
        s.attributes["harbor.attempt"] for s in spans if s.name == "planner.repair"
    ] == [2, 3, 4, 5]


def test_lost_acknowledgement_is_a_read(traces, monkeypatch):
    client = analyst.Client(bearer=CANARY)
    client.release_id = "fixture"
    calls = []

    async def send(op, args):
        calls.append(op)
        if op == "query":
            raise httpx.ReadError(CANARY)
        return {"ticket": CANARY, "state": "queued"}

    monkeypatch.setattr(client, "_send", send)
    with t.span("analyst.ask", "AGENT", root=True):
        answer = asyncio.run(client.call("query", plan={}, idempotency_key=CANARY))
    assert answer["recovered"] and calls == ["query", "status"]
    status, query, _ = traces()
    assert status.parent.span_id == query.context.span_id
    assert (
        query.attributes["harbor.acknowledgement_lost"]
        and query.attributes["harbor.recovered"]
    )


def test_missing_credentials_are_a_noop(monkeypatch, caplog):
    monkeypatch.setenv("HARBOR_TRACING", "1")

    def missing(*args):
        raise OSError(CANARY)

    monkeypatch.setattr(t.Path, "read_text", missing)
    t.configure("semantic")
    assert t._backend is None and CANARY not in caplog.text
    with t.span("report.execute", root=True):
        assert t.headers() == {}


def test_worker_import_without_tracing_extra():
    import subprocess
    import sys

    subprocess.run(
        [
            sys.executable,
            "-c",
            """
import sys
sys.modules['opentelemetry.sdk'] = None
from harbor import change_worker, telemetry
assert 'harbor._phoenix' not in sys.modules
assert telemetry.context() is None
""",
        ],
        check=True,
    )


def test_rollback_and_authentication_setup(tmp_path):
    """Exercise the deployment entry point with a recording stub, never a Docker daemon."""
    import os
    import shutil
    import subprocess
    from pathlib import Path

    deployment = tmp_path / "deployment"
    deployment.mkdir()
    script = deployment / "operational"
    shutil.copy(Path("deployment/operational"), script)
    docker = tmp_path / "docker"
    docker.write_text('#!/bin/sh\necho "$@" >>docker.log\n')
    docker.chmod(0o700)
    profile = Path(".env.example").read_text()
    (tmp_path / ".env").write_text(profile)
    state = tmp_path / "output/demo7"
    for f in ("heartbeat/clock", "bundles/ops_reporting/manifest.json"):
        (state / f).parent.mkdir(parents=True)
        (state / f).touch()

    def run(action, key=None, check=True):
        return subprocess.run(
            [str(script), action],
            input=key,
            text=True,
            capture_output=True,
            env={**os.environ, "PATH": str(tmp_path) + os.pathsep + os.environ["PATH"]},
            check=check,
        )

    run("phoenix-setup")
    auth = state / "phoenix/server.env"
    assert auth.stat().st_mode & 0o077 == 0
    server = auth.read_text()
    run("phoenix-setup")
    assert auth.read_text() == server
    (tmp_path / ".env").write_text(
        profile.replace("HARBOR_TRACING=0", "HARBOR_TRACING=1")
    )
    assert run("start", check=False).returncode != 0
    run("phoenix-key", CANARY)
    assert (state / "phoenix/exporter.key").stat().st_mode & 0o077 == 0
    auth.write_text("")
    assert run("start", check=False).returncode != 0
    auth.write_text(server)
    run("phoenix-reload")
    commands = (tmp_path / "docker.log").read_text()
    assert CANARY not in commands and server not in commands
    assert (
        "--force-recreate semantic" in commands
        and "--force-recreate analyst" in commands
    )
    (tmp_path / ".env").write_text(profile)
    run("phoenix-stop")
    assert (tmp_path / "docker.log").read_text().endswith("stop phoenix\n")


def test_operational_stage_hooks(monkeypatch, traces, tmp_path):
    """Fixture reads exercise the real timing boundaries with no external connections."""
    from contextlib import nullcontext

    from harbor import directory, graph, native, operational
    from harbor.runtime import Runtime

    reader = object.__new__(native.Reader)
    reader.manifest = {"parts": {"0": {}}, "generation": "fixture"}
    monkeypatch.setenv("GRAPH_VERSION", "fixture")
    monkeypatch.setenv("HC16_HOME", str(tmp_path))
    monkeypatch.setattr(directory, "read_index", lambda *args: [])
    monkeypatch.setattr(
        operational, "checkpoint", lambda *args: {"generation": "fixture"}
    )
    monkeypatch.setattr(reader, "_rows", lambda *args: [])
    monkeypatch.setattr(
        operational,
        "Reader",
        lambda name: SimpleNamespace(open=lambda systems: nullcontext(reader)),
    )
    monkeypatch.setattr(operational, "journal", lambda db, source: [])
    monkeypatch.setattr(operational, "clock", lambda: "2026-01-31T23:59:59.000000Z")
    monkeypatch.setattr(graph, "_query", lambda *args: [])
    rt = object.__new__(Runtime)
    rt.meta = {"operational": True}

    def evaluate(bound, progress):
        reader.rows("accounts", 0)
        graph.query(None, CANARY, CANARY, CANARY, [])
        return {"summary": {}}

    rt._evaluate = evaluate
    with t.span("report.execute", root=True):
        rt.run(plan("groups"))
    cut, evaluation, job = traces()
    assert cut.name == "report.cut" and evaluation.name == "report.evaluate"
    assert cut.parent.span_id == evaluation.parent.span_id == job.context.span_id
    assert cut.attributes["harbor.journal.core.calls"] == 1
    assert evaluation.attributes["harbor.native.core.calls"] == 1
    assert evaluation.attributes["harbor.graph.fuseki.calls"] == 1
    assert evaluation.attributes["harbor.category"] == "groups"
    assert (
        CANARY.encode() not in encode_spans([cut, evaluation, job]).SerializeToString()
    )


@pytest.mark.parametrize("cancel", [True, False])
def test_duplicate_submission_and_terminal_state(tmp_path, traces, cancel):
    svc, _, headers = make_service(tmp_path)
    release = threading.Event()
    running = threading.Event()

    def worker(bound, progress):
        progress(0, 1)
        running.set()
        assert release.wait(5)
        raise RuntimeError(CANARY)

    svc.rt.run = worker
    args = {"plan": plan().model_dump(), "idempotency_key": CANARY}
    try:
        with t.span("semantic.query", root=True):
            ticket = svc.call(headers, "query", args, "REST")["ticket"]
        assert running.wait(2)
        with t.span("semantic.query", root=True):
            assert svc.call(headers, "query", args, "REST")["ticket"] == ticket
        if cancel:
            assert (
                svc.call(headers, "cancel", {"ticket": ticket}, "REST")["state"]
                == "cancelled"
            )
    finally:
        release.set()
        svc.shutdown.set()
        svc.pool.shutdown()
    first, duplicate, job = traces()
    assert duplicate.attributes["harbor.receipt_reused"]
    assert job.parent.span_id == first.context.span_id
    assert job.attributes["harbor.outcome"] == (
        "already_terminal" if cancel else "failed"
    )
    assert (
        CANARY.encode() not in encode_spans([first, duplicate, job]).SerializeToString()
    )


def test_authenticated_otlp_wire_format(monkeypatch):
    from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import (
        ExportTraceServiceRequest,
    )

    received = []
    client = httpx.Client

    def accept(request):
        assert str(request.url) == "http://phoenix:6006/v1/traces"
        assert request.headers["authorization"] == "Bearer " + CANARY
        assert request.headers["content-type"] == "application/x-protobuf"
        assert CANARY.encode() not in request.content
        received.append(ExportTraceServiceRequest.FromString(request.content))
        return httpx.Response(200)

    monkeypatch.setattr(
        httpx,
        "Client",
        lambda **kw: client(transport=httpx.MockTransport(accept), **kw),
    )
    monkeypatch.setattr(t, "_backend", Backend("semantic", PhoenixExporter(CANARY)))
    with t.span("semantic.query", root=True):
        t.result({"ticket": CANARY, "state": "queued"})
    t.shutdown()
    (request,) = received
    (resource,) = request.resource_spans
    assert {a.key: a.value.string_value for a in resource.resource.attributes} == {
        "service.name": "harbor-semantic",
        "openinference.project.name": "harbor-credit-2",
    }
    (span,) = resource.scope_spans[0].spans
    assert span.name == "semantic.query"
    assert {a.key: a.value.string_value for a in span.attributes} == {
        "openinference.span.kind": "CHAIN",
        "harbor.outcome": "queued",
    }
