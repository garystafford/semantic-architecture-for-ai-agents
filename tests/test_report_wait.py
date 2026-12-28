"""One authorized server wait per report, with independent readers and jobs."""

import asyncio
import json
import threading
from types import SimpleNamespace

import httpx
import pytest

from harbor.api import create_app
from tests.test_harbor import make_service, plan


@pytest.mark.parametrize("channel", ["REST", "MCP"])
@pytest.mark.parametrize("outcome", ["completed", "failed", "cancelled", "revoked"])
def test_wait_for_report(tmp_path, channel, outcome):
    service, owner, headers = make_service(tmp_path)
    service.rt.http = SimpleNamespace(close=lambda: None)
    release = threading.Event()
    subscribed = threading.Event()
    original = service.completion

    def subscribe(auth, ticket):
        signal = original(auth, ticket)
        subscribed.set()
        return signal

    def worker(_, progress):
        progress(0, 1)
        if not release.wait(5):
            raise AssertionError("Timed out waiting for test")
        if outcome == "failed":
            raise ValueError("Missing record")
        progress(1, 1)
        return {"rows": [{"r": 1}], "summary": {"status": "complete"}}

    service.completion = subscribe
    service.rt.run = worker
    app = create_app(service)

    async def exercise():
        async with app.router.lifespan_context(app), httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://testserver",
            headers={**headers, "Accept": "application/json, text/event-stream"},
        ) as http:
            args = {"plan": plan().model_dump(), "idempotency_key": "first"}
            receipt = (await http.post("/v2/query", json=args)).json()
            job = {"ticket": receipt["ticket"]}
            other = {"x-interaction": "other_session_0001"}
            denied = await http.post("/v2/wait", json=job, headers=other)
            assert denied.status_code == 403
            assert not service._signals

            async def wait():
                if channel == "REST":
                    return (await http.post("/v2/wait", json=job)).json()
                response = await http.post(
                    "/mcp/",
                    json={
                        "jsonrpc": "2.0",
                        "id": 1,
                        "method": "tools/call",
                        "params": {"name": "wait", "arguments": job},
                    },
                )
                return json.loads(response.json()["result"]["content"][0]["text"])

            try:
                first = asyncio.create_task(wait())
                assert await asyncio.to_thread(subscribed.wait, 3)
                assert not first.done()
                if outcome == "cancelled":
                    await http.post("/v2/cancel", json=job)
                else:
                    if outcome == "revoked":
                        with service.tx() as c:
                            c.execute("INSERT INTO revoked VALUES(?)", (owner,))
                    release.set()
                result = await asyncio.wait_for(first, 3)
                if outcome == "revoked":
                    assert result == {"error": "Access denied"}
                else:
                    assert result["state"] == outcome
                    # A late reader never misses the notification.
                    assert await asyncio.wait_for(wait(), 3) == result
                assert not service._signals
                with service.tx() as c:
                    assert c.execute(
                        "SELECT COUNT(*) FROM actions WHERE action='status'"
                    ).fetchone()[0] == 0
            finally:
                release.set()

    asyncio.run(exercise())


def test_two_workers_run_while_a_reader_waits(tmp_path):
    service, _, headers = make_service(tmp_path)
    ready = threading.Barrier(3)
    release = threading.Event()

    def worker(_, progress):
        progress(0, 1)
        ready.wait(timeout=4)
        assert release.wait(4)
        progress(1, 1)
        return {"rows": [], "summary": {"status": "complete"}}

    service.rt.run = worker

    def submit(key):
        args = {"plan": plan().model_dump(), "idempotency_key": key}
        return service.call(headers, "query", args, "REST")["ticket"]

    try:
        first = submit("first")
        signal = service.completion(headers, first)
        assert signal is service.completion(headers, first)
        second = submit("second")
        other = service.completion(headers, second)
        ready.wait(timeout=4)
        assert first != second and signal is not other
        assert not signal.done() and not other.done()
        release.set()
        for ticket, future in ((first, signal), (second, other)):
            future.result(timeout=4)
            result = service.call(headers, "wait", {"ticket": ticket}, "REST")
            assert result["state"] == "completed"
        assert not service._signals
    finally:
        release.set()
        service.shutdown.set()
        service.pool.shutdown()
