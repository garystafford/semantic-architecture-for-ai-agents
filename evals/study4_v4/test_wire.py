"""Inspect actual SDK serialization with an offline transport. Validate caps and pricing."""

import json, httpx, pytest
from openai import OpenAI
from .run import (
    Ledger,
    Journal,
    converse,
    DEMO,
    CONTEXT,
    MAX_OUTPUT,
    micro_usd,
    Halt,
    fingerprint,
)
from .test_offline import FakeDB
from evals.native.run import fingerprint as baseline
from .wire import examine


@pytest.mark.parametrize("arm", list("ABE"))
def test_wire(arm, tmp_path):
    seen = []

    def handle(req):
        body = json.loads(req.content)
        examine(body)
        assert body["input"][0]["content"] == DEMO
        seen.append(body)
        return httpx.Response(
            200,
            json=dict(
                id="offline",
                object="response",
                created_at=1,
                model="gpt-6.2-sol",
                status="completed",
                output=[
                    dict(
                        type="message",
                        id="m",
                        role="assistant",
                        status="completed",
                        content=[dict(type="output_text", text="{}", annotations=[])],
                    )
                ],
                reasoning=dict(effort="medium"),
                usage=dict(input_tokens=500, output_tokens=4000, total_tokens=4500),
            ),
        )

    with OpenAI(
        api_key="offline",
        max_retries=0,
        http_client=httpx.Client(transport=httpx.MockTransport(handle)),
    ) as client:
        client.offline_script = True
        ledger = Ledger(20_000_000, CONTEXT)
        converse(
            arm,
            "analyst",
            DEMO,
            FakeDB(),
            client,
            ledger,
            Journal(tmp_path / "journal"),
        )
    assert len(seen) == 1 and ledger.spent == 41250 and not ledger.pending
    with pytest.raises(Halt):
        examine(dict(seen[0], max_output_tokens=2200))


def test_limits():
    assert micro_usd(CONTEXT, MAX_OUTPUT) == 6530000
    assert micro_usd(272000, 100) == 681000
    assert micro_usd(272001, 100) == 1361505
    assert fingerprint()["output"] is None
    for item in ["rounds", "deadline"]:
        assert fingerprint()[item] == baseline()[item]
    l = Ledger(6530000, CONTEXT)
    l.reserve()
    l.reconcile(CONTEXT, MAX_OUTPUT)
    assert l.spent == l.cap
    with pytest.raises(Halt):
        l.reserve()
