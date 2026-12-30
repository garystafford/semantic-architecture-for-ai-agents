"""Private OTel provider for Harbor. Imported only when the tracing extra is enabled."""

import logging
from threading import Thread

import httpx
from opentelemetry import trace
from opentelemetry.context import Context
from opentelemetry.exporter.otlp.proto.common.trace_encoder import encode_spans
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import (
    BatchSpanProcessor,
    SpanExporter,
    SpanExportResult,
)
from opentelemetry.trace.propagation.tracecontext import TraceContextTextMapPropagator

log = logging.getLogger(__name__)
propagation = TraceContextTextMapPropagator()


class PhoenixExporter(SpanExporter):
    """OTLP/HTTP with a fixed destination. Never log response bodies or forward credentials."""

    def __init__(self, key):
        self.client = httpx.Client(
            headers={
                "Authorization": "Bearer " + key,
                "Content-Type": "application/x-protobuf",
            },
            trust_env=False,
            timeout=1.5,
            follow_redirects=False,
        )

    def export(self, spans):
        try:
            data = encode_spans(spans).SerializeToString()
            with self.client.stream(
                "POST", "http://phoenix:6006/v1/traces", content=data
            ) as res:
                res.raise_for_status()
            return SpanExportResult.SUCCESS
        except Exception:  # noqa: BLE001 - tracing failures must never affect a report or expose exception text
            log.warning("Phoenix export failed, dropped %d spans", len(spans))
            return SpanExportResult.FAILURE

    def shutdown(self):
        self.client.close()


class Backend:
    def __init__(self, service, exporter):
        # Avoid auto-detected resource attributes and global provider/instrumentor state.
        self.provider = TracerProvider(
            resource=Resource(
                {
                    "service.name": "harbor-" + service,
                    "openinference.project.name": "harbor-credit-2",
                }
            ),
            shutdown_on_exit=False,
        )
        self.provider.add_span_processor(
            BatchSpanProcessor(
                exporter,
                max_queue_size=2048,
                max_export_batch_size=128,
                schedule_delay_millis=500,
            )
        )
        self.tracer = self.provider.get_tracer("harbor.operational")

    def start(self, name, kind, parent, link):
        links = [trace.Link(link)] if link else []
        return self.tracer.start_span(
            name,
            context=parent if parent is not None else Context(),
            links=links,
            attributes={"openinference.span.kind": kind},
        )

    @staticmethod
    def context(span):
        return trace.set_span_in_context(
            trace.NonRecordingSpan(span.get_span_context()), Context()
        )

    @staticmethod
    def extract(headers):
        parent = propagation.extract(
            {"traceparent": headers.get("traceparent", "")}, context=Context()
        )
        if trace.get_current_span(parent).get_span_context().is_valid:
            return parent

    @staticmethod
    def inject(context):
        carrier = {}
        propagation.inject(carrier, context=context)
        return carrier

    @staticmethod
    def finish(span, error):
        span.set_status(trace.StatusCode.ERROR if error else trace.StatusCode.OK)
        span.end()

    def close(self):
        # The SDK can spend much longer draining a saturated queue than the server can wait.
        worker = Thread(target=self.provider.shutdown, daemon=True)
        worker.start()
        worker.join(2)
        if worker.is_alive():
            log.warning("Phoenix flush deadline reached, pending spans may be lost")
