"""Local service regressions supplementing the two real browser transports.

These use temporary databases and controlled runtime outputs. They do not add
hosted scenarios or establish production-scale performance.
"""

from unittest.mock import Mock

import pytest
from tests.test_harbor import make_service, plan

from harbor.planner import finish
from harbor.service import Denied


def test_whole_result_ratio_recomputed_with_unequal_weights():
    request = plan(
        select={"used": "$drawn_usd", "available": "$undrawn_usd"},
        measures={"drawn": ["sum", "used"], "remaining": ["sum", "available"]},
        derive={
            "committed": ["add", "drawn", "remaining"],
            "utilization": ["div", "drawn", "committed"],
        },
    )
    rows = [
        {"used": 1, "available": 0, "_ref": [0, "groups", "X"]},
        {"used": 0, "available": 99, "_ref": [0, "groups", "Y"]},
    ]
    assert finish(request, rows, None, 0)[0]["utilization"] == 0.01
    rows[1]["available"] = None
    assert finish(request, rows, None, 0)[0]["utilization"] is None


def close(s):
    s.shutdown.set()
    s.pool.shutdown(wait=True)


def test_partial_checkpoint_survives_only_as_failure(tmp_path, monkeypatch):
    service, _, headers = make_service(tmp_path)
    submit = Mock()
    monkeypatch.setattr(service.pool, "submit", submit)
    request = {"plan": plan().model_dump(), "idempotency_key": "request-1"}
    try:
        # Discard the response as if the client disconnected before it arrived.
        service.call(headers, "query", request, "REST")
        ticket = service.call(headers, "query", request, "MCP")["ticket"]
        assert submit.call_count == 1
        with service.tx() as c:
            assert c.execute("select count(*) from jobs").fetchone()[0] == 1
            c.execute(
                "update jobs set state='running',done=2,n=5 where id=?", (ticket,)
            )
            service.disclosure(c, range(5), "gross", "first")
    finally:
        close(service)
    restored, _, headers = make_service(tmp_path)
    try:
        status = restored.call(headers, "status", {"ticket": ticket}, "REST")
        assert (
            status["state"] == "failed"
            and status["verified"] == 2
            and status["partitions"] == 5
        )
        assert "interrupted" in status["error"]
        with pytest.raises(ValueError, match="result not ready"):
            restored.call(headers, "page", {"ticket": ticket}, "MCP")
        with restored.tx() as c:
            c.execute("update jobs set expiration=0")
            assert c.execute("select count(*) from releases").fetchone()[0] == 1
            with pytest.raises(Denied):
                restored.disclosure(c, range(6), "gross", "next")
    finally:
        close(restored)


def test_unrecognized_or_missing_continuation_record(tmp_path, monkeypatch):
    svc, _, headers = make_service(tmp_path)

    def compute(p, progress):
        progress(1, 1)
        return {"rows": [{"id": 1}, {"id": 2}], "summary": {"status": "complete"}}

    monkeypatch.setattr(svc.rt, "run", compute, raising=False)
    try:
        j = svc.call(
            headers,
            "query",
            {"plan": plan(page_size=1).model_dump(), "idempotency_key": "first"},
            "REST",
        )
        svc.pool.shutdown(wait=True)
        ticket = j["ticket"]
        first = svc.call(headers, "page", {"ticket": ticket}, "REST")
        assert first["offset"] == 0 and first["rows"] == [{"id": 1}]
        with svc.tx() as c:
            c.execute("delete from pages where id=?", (first["next"],))
        with pytest.raises(Denied):
            svc.call(
                headers, "page", {"ticket": ticket, "cursor": first["next"]}, "MCP"
            )
        start = svc.call(headers, "page", {"ticket": ticket, "cursor": ""}, "MCP")
        assert start["offset"] == 0 and start["rows"] == first["rows"]
    finally:
        close(svc)
