from .tools import Session, specifications
from .contract import dump, digest, ROOT, PROMPT, ROLES, Halt, DAY
from .cases import QUESTIONS
from .run import Ledger, CONTEXT
from .sources import Native
from .documentation import DOCUMENTS
from .wire import examine
from .billing import metered
import pytest, json

D = ROOT / "output/native/study4-v41-001"


def test_structure():
    a, b, e = map(specifications, "ABE")
    assert a == b[:-1] == e[:-2] and b == e[:-1]
    assert len(set(QUESTIONS)) == 3
    assert not any(
        w in (PROMPT + dump(a) + dump(DOCUMENTS)).lower()
        for w in [
            "meridian",
            "springcrest",
            "ontology",
            "11,000",
            "analyze_exposure",
            "project_credit",
        ]
    )


def test_budget():
    l = Ledger(12000000, CONTEXT)
    l.reserve()
    assert l.pending == 6530000
    l.reconcile(10000, 1000, 5000, 2000)
    assert l.spent == 21500
    with pytest.raises(Halt):
        Ledger(6529999, CONTEXT).reserve()


def test_wire():
    b = dict(
        model="gpt-6.2-sol",
        reasoning={"effort": "medium"},
        store=False,
        service_tier="default",
        parallel_tool_calls=False,
    )
    examine(b)
    with pytest.raises(Halt):
        examine(dict(b, max_output_tokens=2200))


def test_state():
    with Native() as db:
        assert db.attest() == json.loads((D / "sources.json").read_text())


@pytest.mark.parametrize("arm", list("ABE"))
def test_tools(arm):
    with Native() as db:
        s = Session(arm, "analyst", db, lambda *a, **kw: None)

        def get(req):
            result = s.call("read", dict(requests=dump([req])))[0]
            assert result.get("refs"), result.get("error")
            return result

        def sql(src, t, extra=""):
            return get(dict(source=src, sql="SELECT * FROM n41_" + t + extra))

        parties = get(dict(source="kyc", collection="n41_parties", filter={}))
        get(dict(source="kyc", collection="n41_ownership", filter={}))
        ids = [v["_id"] for v in parties["rows"]]
        assert len(ids) == 13
        matches = s.call("identity", dict(ids=ids))
        assert len(matches["matches"]) >= 52
        assert s.call("policy", {}) == DOCUMENTS
        dates = " WHERE as_of='2025-12-31'"
        lines = sql("lending", "lines", dates)
        acc = sql("core", "accounts", dates)
        marks = sql("trading", "marks", dates)
        limits = sql("risk", "ceilings", dates)
        gs = sql("lending", "guarantees")
        if arm == "A":
            assert s.kb is None and s.call("ontology", {}) == {"error": "denied"}
        else:
            result = s.call("ontology", {})
            kinds = {v["id"].split(":")[0] for v in result["inferences"]}
            assert kinds == {"controls", "controlledAtPriorClose", "providesSupportTo"}
            assert all(
                set(v["rows"])
                <= (s.records.keys() | {r["ref"] for r in matches["matches"]})
                for v in result["inferences"]
            )
        result = s.call(
            "measure",
            dict(name="exposure", refs=[x["page"] for x in [lines, acc, marks]]),
        )
        if arm != "E":
            assert result == {"error": "denied"}
        else:
            assert len(result["values"]) == 13 and not result["gaps"]
            assert all(
                v["gross_usd"] == v["funded"] + v["undrawn"] / 2 + v["positive_marks"]
                for v in result["values"].values()
            )
            covers = s.call(
                "measure",
                dict(name="cover", refs=[x["page"] for x in [lines, acc, gs]]),
            )
            assert len(covers["values"]) == 6 and not covers["gaps"]
            assert sum(k.startswith("lines:") for k in covers["contributing"]) == 6
            prev = sql("core", "accounts", " WHERE as_of='2024-12-31'")
            assert "error" in s.call(
                "measure", dict(name="exposure", refs=[prev["page"], acc["page"]])
            )
        assert s.call(
            "read",
            dict(
                requests=dump(
                    [dict(source="core", sql="SELECT * FROM e3_bank_accounts")]
                )
            ),
        ) == [{"error": "denied"}]
