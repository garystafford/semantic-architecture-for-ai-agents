"""The paid regression must share one fail-closed meter across all workers."""

import asyncio
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from harbor.contract import digest
from scripts import portfolio_sol as sol


def request():
    return {
        "model": "gpt-6.2-sol",
        "input": [{"role": "user", "content": "Which group is over its limit?"}],
        "reasoning": {"effort": "medium"},
        "text": {"format": {"type": "json_object"}},
        "max_output_tokens": 1200,
        "store": False,
    }


def response():
    return SimpleNamespace(
        model="gpt-6.2-sol",
        service_tier="default",
        status="completed",
        id="resp_unit",
        output_text='{"choice":"groups"}',
        usage=SimpleNamespace(
            input_tokens=100,
            output_tokens=20,
            input_tokens_details=SimpleNamespace(cached_tokens=40),
            output_tokens_details=SimpleNamespace(reasoning_tokens=5),
        ),
    )


def test_meter_lock_and_restart(tmp_path):
    path = sol.init(tmp_path)

    def worker(i):
        return sol.Meter(path, str(i)).reserve(str(i), "MCP", "prompt")

    with ThreadPoolExecutor(max_workers=8) as pool:
        grants = list(pool.map(worker, range(16)))
    meters = sol.Meter(path, "retry")
    granted = sum(i is not None for i in grants)
    assert 0 < granted < 16
    assert meters.totals()["upper_bound"] == granted * sol.RESERVE < 7_000_000_000
    assert (granted + 1) * sol.RESERVE >= 7_000_000_000
    assert worker(17) is None
    with pytest.raises(FileExistsError):
        sol.init(tmp_path)
    assert meters.totals()["pending"] == granted


def test_meter_refuses_even_exact_limit(tmp_path, monkeypatch):
    meter = sol.Meter(sol.init(tmp_path), "preflight")
    monkeypatch.setattr(sol, "LIMIT", sol.RESERVE)
    with pytest.raises(ValueError, match="limit"):
        meter.reserve("test", "REST", "hash")


def test_meter_counts_reasoning_once(tmp_path):
    meter = sol.Meter(sol.init(tmp_path), "book")
    api = SimpleNamespace(
        responses=SimpleNamespace(create=AsyncMock(return_value=response()))
    )
    r = asyncio.run(meter.create(api, request(), "test", "REST"))
    api.responses.create.assert_awaited_once_with(**request(), service_tier="default")
    usage = meter.totals()
    assert usage["estimate"] == 60 * 2000 + 40 * 100 + 20 * 10000
    assert usage["upper_bound"] == 100 * 5000 + 20 * 10000
    assert usage["requests"] == 1 and not usage["pending"]
    with meter.db() as db:
        assert db.execute("SELECT output_hash,reasoning FROM calls").fetchone() == (
            digest(r.output_text),
            5,
        )
    with pytest.raises(ValueError, match="missing reservation"):
        meter.settle(1, r)


def test_provider_timeout_keeps_reservation_and_stops(tmp_path):
    meter = sol.Meter(sol.init(tmp_path), "edge")
    api = SimpleNamespace(
        responses=SimpleNamespace(create=AsyncMock(side_effect=TimeoutError()))
    )
    with pytest.raises(TimeoutError):
        asyncio.run(meter.create(api, request(), "one", "MCP"))
    assert meter.totals()["upper_bound"] == sol.RESERVE
    with pytest.raises(ValueError, match="unresolved"):
        asyncio.run(meter.create(api, request(), "two", "REST"))
    assert api.responses.create.await_count == 1


def test_meter_blocks_mismatched_model_and_tier(tmp_path):
    meter = sol.Meter(sol.init(tmp_path), "browser")
    api = SimpleNamespace(responses=SimpleNamespace(create=AsyncMock()))
    with pytest.raises(ValueError, match="model settings"):
        asyncio.run(meter.create(api, dict(request(), model="wrong"), "test", "REST"))
    no_effort = request()
    del no_effort["reasoning"]
    with pytest.raises(ValueError, match="model settings"):
        asyncio.run(meter.create(api, no_effort, "test", "REST"))
    api.responses.create.assert_not_awaited()
    r = response()
    r.service_tier = "priority"
    api.responses.create.return_value = r
    with pytest.raises(ValueError, match="model or tier"):
        asyncio.run(meter.create(api, request(), "test", "REST"))
    assert meter.totals()["upper_bound"] == sol.RESERVE


def test_sol_requires_explicit_shared_ledger(tmp_path, monkeypatch):
    monkeypatch.delenv("HC16_SOL_LEDGER", raising=False)
    monkeypatch.setenv("OPENAI_API_KEY", "fixture")
    monkeypatch.setenv("HC16_PROVIDER", "openai")
    monkeypatch.setenv("HC16_PAID_ENABLED", "0")
    folder = tmp_path / "browser"
    assert sol.validation(folder) is None
    monkeypatch.setenv("HC16_PAID_ENABLED", "1")
    with pytest.raises(ValueError, match="missing hosted ledger"):
        sol.validation(folder)
    monkeypatch.setenv("HC16_SOL_LEDGER", str(sol.init(tmp_path)))
    with pytest.raises(ValueError, match="wrong ledger"):
        sol.validation(folder / "accidental")
    assert sol.validation(folder).run == "browser"
    monkeypatch.setenv("HC16_PAID_ENABLED", "0")
    with pytest.raises(ValueError, match="explicit hosted"):
        sol.validation(folder)


def test_posting_identifiers_and_one_payment_detail():
    import json

    from demo.banking_reports import prepare

    async def report(detail, attribute):
        async def generate(messages, *, schema):
            assert "identifiers" in messages[0]["content"]
            assert set(schema["properties"]["attribute"]["enum"]) == {
                "purpose",
                "counterparty",
                "unsupported",
            }
            return json.dumps({"account": "AC-92", "entry": 14, "attribute": attribute})

        return await prepare(
            f"Show account, sequence and recorded {detail} for entry 14 of account AC-92 booked in June 2026. Preserve missing information.",
            "2026-06-30",
            ["person"],
            {"sources": ["postings"], "operations": []},
            generate,
            None,
            "demo",
        )

    for field in ["purpose", "counterparty"]:
        plan = asyncio.run(report(field, field))
        assert plan["select"] == {k: "$" + k for k in ("account", "seq", field)}
        assert plan["where"] == ["and", ["eq", "$account", "AC-92"], ["eq", "$seq", 14]]
        assert asyncio.run(report("purpose and counterparty", field)) is None
        assert asyncio.run(report(field, "unsupported")) is None


def test_audit_rejects_unbacked_or_changed_output(tmp_path):
    import json

    meter = sol.Meter(sol.init(tmp_path), "book")
    r = response()
    i = meter.reserve("s", "REST", "prompt")
    meter.settle(i, r)
    folder = tmp_path / "book"
    host = folder / "host"
    host.mkdir(parents=True)
    (folder / "sample.REST.json").write_text(json.dumps({"interaction": "s"}))
    item = {
        "action": "ask",
        "interaction": "s",
        "channel": "REST",
        "model_config": {
            "id": "gpt-6.2-sol",
            "provider": "openai",
            "effort": "medium",
            "enabled": True,
        },
        "raw_model_outputs": [r.output_text],
    }
    data = {"sample.REST": ("matched", "book")}
    with pytest.raises(ValueError, match="missing host"):
        sol.reconcile(tmp_path, {}, data, set())
    path = host / "test.json"
    path.write_text(json.dumps(item))
    assert sol.reconcile(tmp_path, {}, data, set())["selected_calls"] == 1
    item["raw_model_outputs"] = ['{"report":"unverified"}']
    path.write_text(json.dumps(item))
    with pytest.raises(ValueError, match="output mismatch"):
        sol.reconcile(tmp_path, {}, data, set())


def test_paged_groups_use_discovered_count_and_id():
    import json

    from demo.credit_questions import group_request
    from harbor.planner import Plan

    async def choose(messages, *, schema):
        assert "per page" in messages[0]["content"]
        order = "descending member count then ascending group IDs"
        assert order in schema["properties"]["choice"]["enum"]
        return json.dumps({"choice": order})

    req = "List worldwide groups with ID, member count and gross exposure. Sort by member count descending then ID ascending, ten rows per page."
    raw = asyncio.run(
        group_request(req, {"fields": ["party", "members", "gross_usd"]}, choose)
    )
    plan = json.loads(raw)["arguments"]["plan"]
    assert plan["order"] == ["-members", "party"]
    assert plan["select"] == {
        "members": "$members",
        "party": "$party",
        "gross_usd": "$gross_usd",
    }
    assert Plan.model_fields["page_size"].default == 10
