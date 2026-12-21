"""Exercise production request serialization and stopping conditions without sending traffic."""

import httpx, tempfile, openai
from live import *


def simulate(arm, engine, case, profile):
    data = case["data"]
    name = next(n for k, n, *_ in data["entities"] if k == data["root"])
    count = 0

    def respond(req):
        nonlocal count
        body = json.loads(req.content)
        assert (
            len(body["tools"]) == 2
            and body["store"] is False
            and body["tool_choice"] == "required"
        )
        count += 1
        if count == 1:
            toolname = "report"
            args = dict(company=name, report=profile)
        else:
            toolname = "submit"
            x = json.loads(body["input"][-1]["output"])
            args = submission(x.get("rows", {"denied": True}))
        return httpx.Response(
            200,
            json=dict(
                id="mock",
                object="response",
                model=MODEL,
                status="completed",
                created_at=0,
                output=[
                    dict(
                        type="function_call",
                        name=toolname,
                        arguments=service.packed(args),
                        call_id="test" + str(count),
                        id="fc_mock",
                        status="completed",
                    )
                ],
                usage=dict(input_tokens=100, output_tokens=120, total_tokens=220),
            ),
        )

    with (
        tempfile.TemporaryDirectory() as tmp,
        openai.OpenAI(
            api_key="local",
            base_url="https://example.invalid/v1",
            max_retries=0,
            http_client=httpx.Client(transport=httpx.MockTransport(respond)),
        ) as client,
    ):
        result = attempt(client, Budget(CAP), Path(tmp), case, 1, arm, "test", engine)
        assert result["grade"]["passed"] and count == 2
        assert not graded(None, result["calls"], case)["passed"]
        assert not graded(result["answer"], [], case)["passed"]


if __name__ == "__main__":
    base = sys.argv[1] == "base"
    public = load(RUN / "sealed/public-key.json")
    engines = (
        {f"T1-{arm}": backend(RUN / "qualification" / arm / "base") for arm in ORDER}
        if base
        else gate()
    )
    n = 0
    for key, engine in engines.items():
        t, arm = key.split("-")
        for c in public:
            if c["code"].startswith(t + "-"):
                (profile,) = [
                    p
                    for p in [
                        "ordinary",
                        "internal",
                        "combined",
                        "vintages",
                        "scenario",
                    ]
                    if modes(p) == c["data"]["modes"]
                ]
                simulate(arm, engine, c, profile)
                n += 1
    for expected, limit in [
        ("budget_guard", RESERVE),
        ("transport_or_usage_error", CAP),
    ]:
        b = Budget(limit)
        b.used = 1
        record = {"requests": []}
        try:
            b.send(None, {}, record, lambda: None)
        except StopStudy as e:
            assert str(e) == expected
        else:
            raise RuntimeError("guard failed")
    print(n, "mock executions passed. Budget and transport stops passed.")
