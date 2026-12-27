"""Receipt recovery is a read, never a second query or model attempt."""

import asyncio
import hashlib
import json
from unittest.mock import AsyncMock, Mock

import httpx
import pytest
from tests.test_harbor import make_service, plan

from demo.analyst import Client, ExceptionGroup, ask, disconnected
from harbor.contract import digest
from harbor.service import Denied


@pytest.fixture()
def queued(tmp_path, monkeypatch):
    service, owner, headers = make_service(tmp_path)
    monkeypatch.setattr(service.pool, "submit", Mock())
    params = {"plan": plan().model_dump(), "idempotency_key": "key1"}
    ticket = service.call(headers, "query", params, "MCP")["ticket"]
    lookup = {
        "receipt_key": "key1",
        "plan_hash": digest(params["plan"]),
        "release_id": "1",
    }
    try:
        yield service, owner, headers, ticket, lookup
    finally:
        assert service.pool.submit.call_count == 1
        service.shutdown.set()
        service.pool.shutdown()


@pytest.mark.parametrize(
    "case",
    [
        "ok",
        "channel",
        "key",
        "session",
        "owner",
        "version",
        "plan",
        "revoked",
        "expiry",
        "purged",
        "mixed",
    ],
)
def test_existing_receipt_only(queued, case, tmp_path):
    service, owner, h, ticket, args = queued
    if case == "key":
        args["receipt_key"] = "other"
    if case == "session":
        h["x-interaction"] = "different_session_001"
    if case == "owner":
        h["authorization"] = "Bearer other"
        (tmp_path / "grants.json").write_text(
            json.dumps(
                {hashlib.sha256(b"other").hexdigest(): "analyst", owner: "analyst"}
            )
        )
    if case == "version":
        args["release_id"] = "2"
    if case == "plan":
        args["plan_hash"] = "bad"
    if case == "mixed":
        args["ticket"] = ticket
    with service.tx() as c:
        if case == "revoked":
            c.execute("insert into revoked values(?)", (owner,))
        if case == "expiry":
            c.execute("update jobs set expiration=0")
        if case == "purged":
            c.execute("update jobs set expiration=0,state='expired',plan=''")
    if case == "ok":
        receipt = service.call(h, "status", args, "MCP")
        assert receipt["ticket"] == ticket and receipt["state"] == "queued"
        assert "ticket" not in service.call(h, "status", {"ticket": ticket}, "MCP")
    else:
        with pytest.raises(ValueError if case == "expiry" else Denied):
            service.call(h, "status", args, "REST" if case == "channel" else "MCP")
    with service.tx() as c:
        assert c.execute("select count(*) from jobs").fetchone()[0] == 1


@pytest.mark.parametrize("channel", ["REST", "MCP"])
@pytest.mark.parametrize("mode", ["recovered", "missing", "offline", "expired"])
def test_lost_response_does_not_repeat_the_query(tmp_path, monkeypatch, channel, mode):
    monkeypatch.setenv("HC16_HOME", str(tmp_path))
    (tmp_path / "secrets").mkdir()
    (tmp_path / "secrets/user-analyst").write_text("test")
    monkeypatch.setattr(asyncio, "sleep", AsyncMock())
    client = Client(channel=channel)
    submitted = []
    reads = []

    async def send(op, args):
        def lost():
            exc = httpx.ReadError("closed")
            raise ExceptionGroup("closed", [exc]) if channel == "MCP" else exc

        if op == "discover":
            return {
                "release_id": "frozen",
                "releases": ["h16demo"],
                "months": ["2025-12-31"],
                "sources": [],
                "operations": ["query"],
            }
        if op == "query":
            submitted.append(args)
            lost()
        assert op == "status" and args == {
            "receipt_key": submitted[0]["idempotency_key"],
            "plan_hash": digest(submitted[0]["plan"]),
            "release_id": "frozen",
        }
        reads.append(args)
        if len(reads) == 1 or mode == "offline":
            lost()
        if mode == "missing":
            return {"error": "Access denied"}
        if mode == "expired":
            return {"error": "expired"}
        return {
            "state": "failed",
            "ticket": "existing",
            "error": "interrupted before verified completion",
        }

    monkeypatch.setattr(client, "_send", send)
    action = json.dumps(
        {
            "operation": "query",
            "arguments": {"plan": {"source": "groups", "select": {"id": "$root"}}},
        }
    )
    generate = AsyncMock(return_value=action)
    result, raw = asyncio.run(
        ask(client, "List all groups", "h16demo", "2025-12-31", generate_fn=generate)
    )
    assert raw == [action] and generate.await_count == 1 and len(submitted) == 1
    assert [e["operation"] for e in client.trace] == ["discover", "query"] + [
        "status"
    ] * len(reads)
    if mode == "recovered":
        assert (
            result["ticket"] == "existing"
            and result["recovered"]
            and result["state"] == "failed"
            and "error" not in result
        )
    else:
        assert (
            result["unconfirmed"]
            and "ticket" not in result
            and "No second query" in result["error"]
        )


def test_mixed_error_is_not_recoverable():
    assert not disconnected(
        ExceptionGroup(
            "mixed", [httpx.ReadError("disconnected"), ValueError("not network")]
        )
    )
