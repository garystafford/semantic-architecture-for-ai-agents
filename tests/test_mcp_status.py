"""A slow ontology lookup must leave the job controls responsive."""

import asyncio
import json
import threading
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import httpx

from harbor.api import create_app


def test_status_during_mcp_discovery():
    started, resume = threading.Event(), threading.Event()

    def serve(headers, operation, args, channel):
        assert channel == "MCP"
        if operation == "discover":
            started.set()
            return {"concurrent": resume.wait(timeout=3)}
        assert operation == "status" and args["ticket"] == "pending"
        resume.set()
        return {"state": "running"}

    async def run():
        service = SimpleNamespace(
            authorize=lambda headers: None,
            call=serve,
            shutdown=threading.Event(),
            pool=ThreadPoolExecutor(max_workers=1),
            rt=SimpleNamespace(http=SimpleNamespace(close=lambda: None)),
        )
        app = create_app(service)
        async with app.router.lifespan_context(app), httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://testserver",
            headers={"Accept": "application/json, text/event-stream"},
        ) as client:
            async def invoke(number, name, **arguments):
                response = await client.post(
                    "/mcp/",
                    json={
                        "jsonrpc": "2.0",
                        "id": number,
                        "method": "tools/call",
                        "params": {"name": name, "arguments": arguments},
                    },
                )
                response.raise_for_status()
                return json.loads(response.json()["result"]["content"][0]["text"])

            lookup = asyncio.create_task(invoke(1, "discover", source="groups"))
            assert await asyncio.to_thread(started.wait, 3)
            assert await invoke(2, "status", ticket="pending") == {"state": "running"}
            assert await lookup == {"concurrent": True}

    asyncio.run(run())
