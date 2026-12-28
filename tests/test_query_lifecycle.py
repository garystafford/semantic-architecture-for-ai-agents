"""Operator validation and server-side report waits. No providers or external data."""

import asyncio
from types import SimpleNamespace

import pytest

from demo.analyst import Client
from harbor.planner import Plan, calculate, field_type


def report(expr):
    return Plan(
        release="h16v5bank",
        as_of="2025-12-31",
        source="group_decisions",
        interpretation="Filter groups",
        where=expr,
    )


@pytest.mark.parametrize(
    "expr",
    [
        ["contains", "$members", "id"],
        ["or", ["eq", "$company", "firm"], ["contains", "$members", "id"]],
        ["contains", ["add", "$members", 1], "id"],
        ["contains", "$discrepancy", "false"],
        ["add", "$company", 2],
        ["days", "$cap_minor", "2025-12-01"],
    ],
)
def test_bad_operands_before_enqueue(expr):
    with pytest.raises(ValueError, match="requires"):
        report(expr)


def test_compatible_operands():
    assert field_type("group_decisions", "members") == "integer"
    assert field_type("asset_claims", "obligations") == "text"
    assert field_type("protection", "obligations") == "integer"
    assert field_type("parties", "sites") == "list"
    report(["and", ["contains", "$company", "group"], ["gt", "$members", 0]])
    assert calculate("contains", "Group", "group")
    assert calculate("contains", ["abc"], "abc")
    assert calculate("contains", None, "abc") is None
    with pytest.raises(ValueError, match="contains requires"):
        calculate("contains", 5, "abc")


@pytest.mark.parametrize("terminal", ["completed", "failed", "cancelled", "expired"])
def test_terminal_status_is_observed_once(terminal):
    ops = []

    async def call(op, ticket):
        assert ticket == "test"
        ops.append(op)
        if op == "page":
            return {"rows": []}
        return {"state": terminal}

    result = asyncio.run(Client.result(SimpleNamespace(call=call), "test"))
    assert ops == ["wait"] + (["page"] if terminal == "completed" else [])
    assert result == ({"rows": []} if terminal == "completed" else {"state": terminal})


@pytest.mark.parametrize(
    "condition", [["gt", "$members", "id"], "$members", ["not", "$cap_minor"]]
)
def test_no_implicit_predicate_casts(condition):
    with pytest.raises(ValueError, match="cannot order|predicate requires"):
        report(condition)


def test_validation_respects_discovery_permissions():
    from harbor.planner import OperandError
    from harbor.service import Service

    svc = SimpleNamespace(
        domains=lambda role: ["h16v5bank"],
        rt=SimpleNamespace(meta={"credit_releases": ["h16v5bank"]}),
    )
    data = report(True).model_dump()
    data["where"] = ["contains", "$members", "sensitive-literal"]
    with pytest.raises(OperandError, match="integer") as failure:
        Service.query_plan(svc, data, "combined")
    assert "sensitive-literal" not in str(failure.value)
    for role in ("relationship", "aggregate", "scenario", "retail"):
        with pytest.raises(ValueError, match="^Invalid request") as rejected:
            Service.query_plan(svc, data, role)
        assert "integer" not in str(rejected.value)
    data["release"] = "h16v5other"
    with pytest.raises(ValueError, match="^Invalid request"):
        Service.query_plan(svc, data, "combined")


def test_rest_and_mcp_use_the_same_authorized_operand_errors():
    import json
    import threading
    from concurrent.futures import ThreadPoolExecutor

    import httpx

    from harbor.api import create_app
    from harbor.service import Service

    data = report(True).model_dump()
    data["where"] = ["contains", "$members", "sensitive-literal"]
    arguments = {"plan": data, "idempotency_key": "once"}
    role = "relationship"
    service = SimpleNamespace(
        authorize=lambda headers: None,
        domains=lambda role: ["h16v5bank"],
        rt=SimpleNamespace(
            meta={"credit_releases": ["h16v5bank"]},
            http=SimpleNamespace(close=lambda: None),
        ),
        shutdown=threading.Event(),
        pool=ThreadPoolExecutor(max_workers=1),
    )

    def serve(headers, operation, args, channel):
        assert operation == "query"
        Service.query_plan(service, args["plan"], role)
        pytest.fail("Invalid query was admitted")

    service.call = serve

    async def run():
        nonlocal role
        app = create_app(service)
        async with app.router.lifespan_context(app), httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://testserver",
            headers={"Accept": "application/json, text/event-stream"},
        ) as client:
            for i, role in enumerate(["relationship", "combined"]):
                rest = await client.post("/v2/query", json=arguments)
                assert rest.status_code == 422
                rpc = await client.post(
                    "/mcp/",
                    json={
                        "jsonrpc": "2.0",
                        "id": i,
                        "method": "tools/call",
                        "params": {"name": "query", "arguments": arguments},
                    },
                )
                result = json.loads(rpc.json()["result"]["content"][0]["text"])
                assert result == rest.json()
                assert ("integer" in result["error"]) == (role == "combined")
                assert "sensitive-literal" not in rpc.text + rest.text

    asyncio.run(run())
