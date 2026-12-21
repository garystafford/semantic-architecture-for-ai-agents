"""Exercise the exact SDK, execution processes, budget and grader offline."""

from cases import *
from agent import Meter, attempt, grade, StopStudy, RESERVE, CAP, stamp
import tempfile, httpx, openai
from concurrent.futures import ThreadPoolExecutor


def mock(case, arm, folder):
    def respond(request):
        body = json.loads(request.content)
        assert (
            body["store"] is False and body["input"][0]["content"] == case["question"]
        )
        if len(body["input"]) == 1 and case["status"] != "unavailable":
            q = case.get("reference", {}).get(
                "sparql" if arm == "sparql" else "sql", "SELECT * WHERE { ?a ?b ?c }"
            )
            args = dict(text=q, measure=case.get("measure", "count"))
            name = "query"
        else:
            name = "submit"
            result = (
                json.loads(body["input"][-1]["output"])
                if len(body["input"]) > 1
                else {}
            )
            args = dict(
                status=case["status"],
                evidence=result.get("number", 0),
                value=result.get("value"),
            )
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
                        arguments=json.dumps(args),
                        call_id="local",
                        id="fc_local",
                        status="completed",
                    )
                ],
                usage=dict(input_tokens=1000, output_tokens=120, total_tokens=1120),
            ),
        )

    with openai.OpenAI(
        api_key="offline",
        base_url="https://example.invalid/v1",
        max_retries=0,
        http_client=httpx.Client(transport=httpx.MockTransport(respond)),
    ) as client:
        with closing(Local(run / "bank.json", arm)) as e:
            r = attempt(client, Meter(CAP), folder, case, 1, arm, e)
            assert r["grade"]["passed"], r
            assert not grade(case, {}, r["calls"])["passed"]
            if case["status"] == "answer":
                assert not grade(case, {**r["answer"], "value": -1}, r["calls"])[
                    "passed"
                ]
                assert not grade(case, r["answer"], [])["passed"]


if __name__ == "__main__":
    run = Path(sys.argv[1])
    freeze = read(run / "freeze.json")
    assert (
        freeze["code"] == hashes(HERE)
        and freeze["inputs"] == sha(run / "bank.json")
        and freeze["design"] == sha(HERE.parent / "README.md")
    )
    pack = read(run / "questions.json")
    verify(run, pack)
    assert len(list(order({c["key"]: c for c in pack}))) == 270
    for arm in ARMS:
        with closing(Local(run / "bank.json", arm)) as e:
            invalid = (
                [
                    "DELETE FROM objects",
                    'ATTACH DATABASE ":memory:" AS alt',
                    "PRAGMA query_only=0",
                ]
                if arm != "sparql"
                else [
                    "DELETE WHERE {?a ?b ?c}",
                    "SELECT * FROM <urn:blocked> WHERE {?s ?p ?o}",
                    "SELECT * WHERE { SERVICE <urn:blocked> {?s ?p ?o} }",
                ]
            )
            for q in invalid:
                assert "error" in e.query(q)
            assert e.execute(dict(text="", measure="count"), True) == {"denied": True}
    with (
        tempfile.TemporaryDirectory() as tmp,
        ThreadPoolExecutor(max_workers=3) as pool,
    ):
        jobs = [pool.submit(mock, c, a, Path(tmp)) for c in pack for a in ARMS]
        for j in jobs:
            j.result()
    meter = Meter(CAP)
    meter.cost = CAP - RESERVE
    meter.held = RESERVE
    try:
        meter.send(None, {}, None, None)
    except StopStudy as ex:
        assert str(ex) == "stop_or_budget"
    else:
        raise AssertionError
    print("90 isolated mock executions and negative checks passed")
    write(
        run / "qualified.json",
        dict(
            passed=True,
            pack=sha(run / "questions.json"),
            freeze=sha(run / "freeze.json"),
            evaluator=sha(Path(__file__).with_name("cases.py")),
            test=sha(Path(__file__)),
            time=stamp(),
        ),
    )
