"""Offline tests. No live client, credential or API access required."""

import json
from collections import Counter
from types import SimpleNamespace

import pytest

from .__main__ import qualify_snapshot, run
from .cases import ARMS, cases
from .check import plan
from .snapshot import encode, load
from .study import (
    MAX_BUDGET,
    RESERVE,
    Budget,
    StopStudy,
    charge,
    estimate,
    execute,
    grade,
    schedule,
)
from .tools import Session, contracts


@pytest.fixture(scope="module")
def data():
    return load()


def test_counterbalance_and_no_answer_keys():
    order = list(schedule())
    assert len(order) == len(set((c.key, r, a) for c, r, a in order)) == 270
    assert len({c.question for c in cases()}) == 30
    for pos in range(3):
        assert Counter((c.key, a) for c, _, a in order[pos::3]) == Counter(
            (c.key, a) for c in cases() for a in ARMS
        )
    assert contracts("semantic") == [
        t for t in contracts("ontology") if t["name"] != "relationships"
    ]
    assert "184200000" not in encode(contracts("sql"))
    assert estimate()["historical_projection_usd"] == pytest.approx(0.208422)


def test_qualify_and_detect_drift(data):
    assert qualify_snapshot(data)["offline_reference_checks"] == 90
    with pytest.raises(ValueError):
        qualify_snapshot({**data, "facts": []})


def test_grading_traps():
    c = cases()[6]
    correct = c.expected
    assert correct["usd"] == 184200000
    calls = [dict(name="measure", result=correct)]
    audit = [dict(financial_read=True, denied=False)]
    assert grade(c, correct, calls, audit)["passed"]
    assert not grade(c, correct, [], [])["passed"]
    for patch in [
        dict(usd=256800000),
        dict(metric="usage"),
        dict(ids=correct["ids"][:-1]),
        dict(usd=True),
        dict(ids=correct["ids"] * 2),
    ]:
        assert not grade(c, {**correct, **patch}, calls, audit)["passed"]
    # Excluding a zero-balance subsidiary gives the same USD and a wrong scope.
    branch = cases()[16]
    assert len(branch.expected["ids"]) == 2 and branch.expected["usd"] == 25400000
    assert cases()[23].expected["usd"] == 0
    assert not grade(
        cases()[-1], cases()[-1].expected, [], [dict(denied=True, financial_read=True)]
    )["passed"]


@pytest.mark.parametrize("arm", ARMS)
def test_pre_read_denial(data, arm):
    s = Session(arm, data, "parent_only")
    for t in contracts(arm)[:-1]:
        assert "denied" in s.run(t["name"], {})["error"]
    assert s.db is s.bank is None and not any(a["financial_read"] for a in s.audit)


def test_sql_isolated(data):
    s = Session("sql", data, "portfolio")
    try:
        for sql in (
            "DELETE FROM facts",
            "PRAGMA table_info(facts)",
            "ATTACH ':memory:' AS other",
            "SELECT * FROM sqlite_master",
            "SELECT randomblob(200000000) AS id",
            "SELECT 1 AS id; DROP TABLE facts",
            "WITH RECURSIVE t(x) AS (VALUES(1) UNION ALL SELECT x+1 FROM t) SELECT sum(x) AS id FROM t",
        ):
            assert "error" in s.run("query", dict(sql=sql))
        for _ in range(2):
            assert s.run("query", dict(sql="SELECT count(*) AS id FROM facts"))[
                "rows"
            ] == [{"id": 408}]
            assert s.audit[-1]["financial_read"]
        assert "error" in s.run("relationships", {})
    finally:
        s.close()


class Script:
    def __init__(self, calls):
        self.responses = self
        self.calls = iter(calls)
        self.n = 0

    def create(self, **payload):
        self.n += 1
        assert payload["store"] is False and payload["tool_choice"] == "required"
        assert not any(
            k in json.dumps(payload, default=vars)
            for k in ('"expected"', '"category"', '"oracle"')
        )
        name, args = next(self.calls)
        usage = SimpleNamespace(
            input_tokens=1000,
            output_tokens=100,
            input_tokens_details=SimpleNamespace(cached_tokens=50),
        )
        item = dict(
            type="function_call",
            call_id=f"c{self.n}",
            name=name,
            arguments=encode(args),
        )

        class Item(SimpleNamespace):
            def model_dump(self, **kwargs):
                return vars(self)

        return SimpleNamespace(
            id=f"r{self.n}",
            model=payload["model"],
            usage=usage,
            status="completed",
            output=[Item(**item)],
        )


def test_full_schedule_with_scripted_tools(data, tmp_path):
    # Script tool choices using reference plans. Test orchestration, not agent ability.
    index = {case.key: i for i, case in enumerate(cases())}

    def sequence():
        for c, _, arm in schedule():
            s = Session(arm, data, c.principal)
            script = []

            def call(tool, **args):
                script.append((tool, args))
                return s.run(tool, args)

            try:
                answer = plan(index[c.key], c, arm, call)
                yield from script
                yield "submit", answer
            finally:
                s.close()

    client = Script(sequence())
    folder = tmp_path / "offline"
    report = run(data, MAX_BUDGET, client, folder)
    assert report["recorded"] == 270 and report["status"] == "complete"
    assert report["spent_usd"] == pytest.approx(client.n * charge(1000, 100, 50) / 1e9)
    assert all(r["passed"] == 90 for r in report["arms"].values())
    assert all(
        d["ties"] == 3
        for d in report["paired_by_question"]["semantic_to_ontology"].values()
    )
    with pytest.raises(FileExistsError):
        run(data, MAX_BUDGET, client, folder)


def test_spend_stop_and_errors(data, tmp_path):
    c = cases()[0]
    client = Script([("find", {"name": "Meridian"})])
    p = tmp_path / "cap.json"
    with pytest.raises(StopStudy, match="budget_guard"):
        execute(c, 1, "semantic", data, client, Budget(RESERVE), p)
    assert client.n == 1 and json.loads(p.read_text())["requests"][0][
        "cost_nano"
    ] == charge(1000, 100, 50)
    p = tmp_path / "missing.json"
    with pytest.raises(StopStudy, match="transport"):
        execute(c, 1, "semantic", data, Script([]), Budget(MAX_BUDGET), p)
    assert json.loads(p.read_text())["requests"][0]["status"] == "unknown_cost"
    client = Script([("find", {"name": "Meridian"})] * 8)
    r = execute(
        c, 1, "sql", data, client, Budget(MAX_BUDGET), tmp_path / "timeout.json"
    )
    assert r["status"] == "round_limit" and not r["grade"]["passed"] and client.n == 8
    with pytest.raises(ValueError):
        Budget(MAX_BUDGET + 1)


def test_sdk_contract_offline(data, tmp_path):
    """Exercise real SDK serialization with an in-process HTTP transport."""
    openai = pytest.importorskip("openai")
    import httpx

    seen = []

    def respond(req):
        body = json.loads(req.content)
        seen.append(body)
        assert body["model"] == "gpt-6-luna" and body["reasoning"]["effort"] == "low"
        assert body["store"] is False and body["parallel_tool_calls"] is False
        if len(seen) == 1:
            name, args = "find", dict(name="Meridian")
        else:
            assert body["input"][-1]["type"] == "function_call_output"
            name, args = "submit", dict(status="clarify", ids=[], metric=None, usd=None)
        return httpx.Response(
            200,
            json=dict(
                id="resp_local",
                object="response",
                model=body["model"],
                status="completed",
                created_at=0,
                output=[
                    dict(
                        type="function_call",
                        name=name,
                        arguments=encode(args),
                        call_id="c" + str(len(seen)),
                        id="fc_local",
                        status="completed",
                    )
                ],
                usage=dict(input_tokens=300, output_tokens=30, total_tokens=330),
            ),
        )

    with openai.OpenAI(
        api_key="offline",
        max_retries=0,
        base_url="https://example.invalid/v1",
        http_client=httpx.Client(transport=httpx.MockTransport(respond)),
    ) as client:
        r = execute(
            cases()[24],
            1,
            "sql",
            data,
            client,
            Budget(MAX_BUDGET),
            tmp_path / "sdk.json",
        )
    assert len(seen) == 2 and r["grade"]["passed"]


def test_missing_usage_stops(data, tmp_path):
    class MissingUsage:
        def create(self, **kwargs):
            return SimpleNamespace(usage=None)

    client = SimpleNamespace(responses=MissingUsage())
    path = tmp_path / "unknown.json"
    with pytest.raises(StopStudy, match="transport_or_usage_error"):
        execute(cases()[0], 1, "sql", data, client, Budget(MAX_BUDGET), path)
    assert json.loads(path.read_text())["requests"][0]["status"] == "unknown_cost"
