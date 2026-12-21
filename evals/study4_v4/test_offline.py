"""No sockets, no model SDK, no held-out questions. Small, invented unit records only."""

from types import SimpleNamespace as NS

import pytest
from rdflib import OWL, RDF, RDFS

from . import knowledge as kb
from .contract import (
    ARMS,
    DAY,
    MODEL,
    OUTPUT,
    PROMPT,
    ROLES,
    SOURCES,
    Denied,
    Halt,
    Invalid,
    dump,
    key,
)
from .grading import FAMILIES, compare, grade, schedule
from .measures import compute
from .queries import compile_read
from .run import Journal, Ledger, converse, live, recover
from .tools import Session, specifications


def edge(i, a, b, kind="control", end=""):
    return {
        "_id": i,
        "holder": a,
        "investee": b,
        "right": kind,
        "valid_from": "2020-01-01",
        "valid_until": end,
    }


edges = [
    edge("1", "P", "Q"),
    edge("2", "Q", "R"),
    edge("3", "P", "S", "minority"),
    edge("4", "P", "T", end="2024-12-31"),
]


def data():
    return {
        "ownership": edges,
        "parties": [{"_id": "P", "is_parent": True}],
        "lines": [
            {
                "line_id": "F",
                "servicing_ref": "X",
                "borrower_id": "B",
                "currency": "EUR",
                "committed_minor": 10000,
                "pledge_id": "U",
            }
        ],
        "pledges": [
            {"pledge_id": "U", "ccy": "EUR", "appraised_minor": 9000, "valued_on": DAY}
        ],
        "accounts": [
            {
                "account": i,
                "loan_ref": "X",
                "ccy": "EUR",
                "closing_minor": 2025,
                "cif": "C",
                "opened": DAY,
            }
            for i in ("A1", "A2")
        ],
        "sureties": [
            {
                "guarantee_id": "G",
                "obligor": "B",
                "currency": "EUR",
                "face_minor": 500,
                "expires": DAY,
            },
            {
                "guarantee_id": "D",
                "obligor": "B",
                "currency": "EUR",
                "face_minor": 750,
                "expires": "2025-12-30",
            },
        ],
        "marks": [
            {
                "trade_id": "T",
                "cp_id": "Z",
                "mark_date": d,
                "exposure_minor": a,
                "ccy": "EUR",
            }
            for d, a in [("2025-12-30", 9900), (DAY, 800)]
        ],
        "fx": [{"ccy": "EUR", "rate_date": DAY, "usd_per_10000": 12500}],
        "ceilings": [
            {
                "policy_id": "L",
                "subject_id": "V",
                "valid_from": DAY,
                "valid_until": DAY,
                "cap_usd": 140,
            }
        ],
    }


def records():
    return {key(t, r): r for t, rows in data().items() for r in rows}


links = {
    ("borrowers", "B"): "P",
    ("customers", "C"): "P",
    ("subjects", "V"): "P",
    ("counterparties", "Z"): "P",
}


class FakeDB:
    def __init__(self):
        self.tables = data()
        self.reads = []

    def read(self, plan):
        self.reads.append(plan.source)
        return iter(self.tables[plan.tables[0]])

    def lookup(self, role, ids, records):
        return [
            {"kyc": v, "directory": t, "local_id": i, "status": "matched"}
            for (t, i), v in links.items()
        ]


def session(a="B", role="analyst"):
    return Session(a, role, FakeDB(), lambda *a, **k: None)


def mongo(t):
    return {"source": "kyc", "collection": "e3_bank_" + t, "filter": {}}


def sql(s, t):
    return {"source": s, "sql": "SELECT * FROM e3_bank_" + t}


reads = [
    mongo("parties"),
    mongo("ownership"),
    sql("core", "accounts"),
    sql("lending", "lines"),
    sql("lending", "sureties"),
    sql("trading", "fx"),
    sql("trading", "marks"),
    sql("risk", "ceilings"),
]


def test_coverage():
    g = kb.load()
    assert [
        len(set(g.subjects(RDF.type, k)))
        for k in [
            OWL.Class,
            OWL.ObjectProperty,
            OWL.DatatypeProperty,
            OWL.TransitiveProperty,
        ]
    ] == [9, 7, 5, 1]
    assert (
        sum(
            str(o).startswith("https://spec.edmcouncil.org")
            for o in g.objects(None, RDFS.subClassOf)
        )
        == 4
    )


def test_ablation_and_provenance():
    ax = (kb.E.controls, RDF.type, OWL.TransitiveProperty)
    for enabled in (True, False, True):
        k = kb.Knowledge(ROLES["analyst"])
        if not enabled:
            k.g.remove(ax)
        result = k.update(records(), links)
        proofs = {p["id"]: p for p in result["inferences"]}
        assert "controls:P:Q" in proofs and ("controls:P:R" in proofs) == enabled
        if enabled:
            assert proofs["controls:P:R"]["rows"] == ["ownership:1", "ownership:2"]
        assert "type:F:FinancialInstrument" in proofs and "type:P:LegalEntity" in proofs
        assert not {"controls:P:S", "controls:P:T"} & proofs.keys()
        assert not any("ownership:4" in x["rows"] for x in result["direct"])
        assert k.update(records(), links) is None
    assert (kb.E.controls, RDF.type, OWL.TransitiveProperty) in kb.load()


def test_missing_correction_isolation():
    k = kb.Knowledge(ROLES["analyst"])
    r = records()
    k.update(r, links)
    del r["ownership:2"]
    assert "controls:P:R" not in dump(k.update(r, links))
    r["ownership:2"] = edge("2", "Q", "Z")
    assert "controls:P:Z" in dump(k.update(r, links))
    assert not session().kb.results


@pytest.mark.parametrize("arm", ["B", "E"])
def test_disabled_engine(monkeypatch, arm):
    monkeypatch.setattr(kb.DeductiveClosure, "expand", lambda *a: None)
    with pytest.raises(Halt):
        session(arm).call("read", {"requests": dump([mongo("ownership")])})


def test_tools():
    a, b, e = [specifications(x) for x in ARMS]
    assert a == b[:-1] == e[:-2] and b == e[:-1]
    assert not any(
        v in (PROMPT + dump(a)).lower()
        for v in ("meridian", "owl", "ontology", "analyze_exposure", "groupmember")
    )
    assert session("A").kb is None
    for tool in (
        "ontology",
        "measure",
        "analyze_exposure",
        "project_credit",
        "groupMember",
    ):
        assert session("A").call(tool, {}) == {"error": "denied"}
    assert session("B").call("measure", {}) == {"error": "denied"}


def test_measures():
    r = records()
    result = compute("excess", list(r) * 2, r, links)
    assert result["values"] == {
        "drawn_usd": 51,
        "unused_usd": 74,
        "derivatives_usd": 10,
        "guarantees_usd": 6,
        "gross_usd": 141,
        "excess_usd": 1,
    }
    assert compute("collateral", list(r) * 2, r, links)["values"] == {
        "collateral_usd": 113
    }
    with pytest.raises(Invalid):
        compute("excess", list(r), r, {})
    with pytest.raises(KeyError):
        compute("gross", ["invented"], r, links)
    del r["marks:T:" + DAY]
    assert compute("derivatives", list(r), r, links)["gaps"]


@pytest.mark.parametrize(
    "q",
    [
        sql("core", "ceilings"),
        sql("core", "secret"),
        {"source": "core", "sql": "DELETE FROM e3_bank_accounts"},
        {"source": "core", "sql": "SELECT * FROM e3_bank_accounts; SELECT 1"},
        {"source": "core", "sql": "SELECT * FROM other.e3_bank_accounts"},
        {"source": "trading", "sql": "SELECT * FROM url('https://invalid.example')"},
        {
            "source": "kyc",
            "collection": "e3_bank_ownership",
            "pipeline": [{"$out": "tmp"}],
        },
        {
            "source": "kyc",
            "collection": "e3_bank_parties",
            "pipeline": [{"$lookup": {"from": "unlisted"}}],
        },
        {"source": "kyc", "collection": "e3_bank_parties", "filter": {"$where": "x"}},
    ],
)
def test_forbidden(q):
    with pytest.raises(Denied):
        compile_read(ROLES["analyst"], q)


@pytest.mark.parametrize(
    "q",
    [
        {
            "source": "core",
            "sql": "SELECT c.cif,SUM(a.closing_minor) FROM e3_bank_accounts a JOIN e3_bank_customers c ON c.cif=a.cif GROUP BY c.cif",
        },
        {
            "source": "core",
            "sql": "WITH RECURSIVE r AS (SELECT * FROM e3_bank_accounts UNION ALL SELECT a.* FROM e3_bank_accounts a JOIN r ON true) SELECT * FROM r",
        },
        {"source": "trading", "sql": "SELECT sum(exposure_minor) FROM e3_bank_marks"},
        {"source": "lending", "sql": "SELECT COUNT(*) FROM e3_bank_lines"},
        {
            "source": "kyc",
            "collection": "e3_bank_parties",
            "pipeline": [{"$group": {"_id": "$jurisdiction", "n": {"$sum": 1}}}],
        },
        {"source": "risk", "sql": "SELECT 'fake' AS policy_id FROM e3_bank_ceilings"},
    ],
)
def test_derived_output_is_not_direct(q):
    assert compile_read(ROLES["analyst"], q).direct is None


def test_denials():
    s = session("A", "no_risk")
    assert (
        s.call("read", {"requests": dump([reads[-1]])}) == [{"error": "denied"}]
        and not s.db.reads
    )
    assert session("A").call("identity", {"ids": ["invented"]}) == {"error": "denied"}
    assert session("B", "direct_only").call(
        "read", {"requests": dump([mongo("ownership")])}
    ) == [{"error": "denied"}]
    k = kb.Knowledge(ROLES["direct_only"])
    assert "controls:P:R" not in dump(k.update(records(), links))


def test_pagination_join():
    s = session("A")
    s.db.tables["parties"] = [{"_id": str(i)} for i in range(201)]
    first = s.read(reads[0])
    second = s.dispatch("next_page", {"token": first["continuation"]})
    last = s.dispatch("next_page", {"token": second["continuation"]})
    assert [len(p["rows"]) for p in (first, second, last)] == [
        100,
        100,
        1,
    ] and "continuation" not in last
    assert len(s.db.reads) == 1
    assert s.call("arithmetic", {"expression": "(0.1 + 0.2)*10"}) == "3.0"
    a, b = s.dispatch("read", {"requests": dump(reads[2:4])})
    assert (
        len(
            s.call(
                "join",
                {
                    "left": a["page"],
                    "right": b["page"],
                    "left_key": "loan_ref",
                    "right_key": "servicing_ref",
                },
            )["rows"]
        )
        == 2
    )


class Script:
    offline_script = True

    def __init__(self, steps):
        self.responses = self
        self.steps = iter(steps)

    def create(self, **kw):
        assert (
            kw["model"] == MODEL
            and not kw["parallel_tool_calls"]
            and "max_output_tokens" not in kw
            and kw["reasoning"] == {"effort": "medium"}
        )
        step = next(self.steps)
        if isinstance(step, Exception):
            raise step
        calls = (
            [
                NS(
                    type="function_call",
                    name=step[0],
                    arguments=dump(step[1]),
                    call_id="offline",
                )
            ]
            if isinstance(step, tuple)
            else []
        )
        return NS(
            model=MODEL,
            id="script",
            usage=NS(input_tokens=1, output_tokens=1),
            output=calls,
            output_text=dump(step),
            status="completed",
        )


@pytest.mark.parametrize("arm", list(ARMS))
def test_scripted_path(tmp_path, arm):
    path = tmp_path / "events"
    refs = [k for k in records() if not k.startswith("pledges:")]
    answer = {
        "status": "answered",
        "answer": "offline test",
        "inferences": [],
        "values": {"gross_usd": 141},
        "entities": ["P"],
        "instruments": ["F", "T", "G"],
        "evidence": refs,
        "limit_decision": "exceeded",
    }
    case = dict(
        question="test",
        role="analyst",
        facts={k: records()[k] for k in refs},
        sources=sorted(SOURCES),
        paths=[refs],
        **answer,
    )
    steps = [
        ("catalog", {}),
        ("read", {"requests": dump(reads)}),
        ("identity", {"ids": ["P"]}),
    ]
    if arm != "A":
        steps.append(("ontology", {}))
    if arm == "E":
        steps.append(("measure", {"name": "excess", "refs": refs}))
    converse(
        arm,
        "analyst",
        "test",
        FakeDB(),
        Script(steps + [answer]),
        Ledger(2000000, 5000),
        Journal(path),
    )
    events = recover(path)
    from .review import preflight

    assert preflight(events)["missing"] == []
    assert grade(events, case, offline=True)["mechanical_pass"]
    with pytest.raises(Halt):
        grade(events, case)
    with pytest.raises(Halt):
        grade([e for e in events if e["event"] != "statement"], case, offline=True)
    for tag in ["request", "usage", "statement_end"] + (
        ["reason", "ontology_load"] if arm != "A" else []
    ):
        with pytest.raises(Halt):
            grade([e for e in events if e["event"] != tag], case, offline=True)
    if arm != "A":
        proof = next(
            p
            for e in events
            if e["event"] == "reason"
            for p in e["inferences"]
            if p["id"] == "controls:P:R"
        )
        proof["rows"].reverse()
        with pytest.raises(Halt):
            grade(events, case, offline=True)
        proof["rows"].reverse()
    if arm == "A":
        with pytest.raises(Halt):
            grade(
                events[:-1] + [{"event": "measure"}] + events[-1:], case, offline=True
            )
    events[-1]["answer"]["evidence"].append("id:borrowers:B")
    assert grade(events, case, offline=True)["mechanical_pass"]
    with pytest.raises(Halt):
        grade([e for e in events if e["event"] != "identity"], case, offline=True)
    events[-1]["answer"]["values"]["gross_usd"] = 142
    assert not grade(events, case, offline=True)["mechanical_pass"]
    events[-1]["answer"]["values"]["gross_usd"] = 141
    events[-1]["answer"]["evidence"].remove("ceilings:L")
    assert not grade(events, case, offline=True)["mechanical_pass"]
    path.write_text(path.read_text().replace("141", "142"))
    with pytest.raises(Halt):
        recover(path)


def test_denied_and_interruption(tmp_path):
    p = tmp_path / "denied"
    converse(
        "A",
        "no_risk",
        "test",
        FakeDB(),
        Script([{"status": "denied", "answer": "Restricted by role."}]),
        Ledger(2000000, 5000),
        Journal(p),
    )
    case = {
        "question": "test",
        "role": "no_risk",
        "facts": {},
        "sources": [],
        "paths": [[]],
        "status": "denied",
        "entities": [],
        "instruments": [],
        "values": {},
        "limit_decision": None,
    }
    assert grade(recover(p), case, offline=True)["mechanical_pass"]
    p = tmp_path / "attempt"
    ledger = Ledger(2000000, 5000)
    with pytest.raises(ConnectionError):
        converse(
            "A",
            "analyst",
            "test",
            FakeDB(),
            Script([ConnectionError()]),
            ledger,
            Journal(p),
        )
    assert ledger.pending
    with pytest.raises(Halt):
        recover(p)
    with pytest.raises(FileExistsError):
        Journal(p)
    with pytest.raises(Halt):
        ledger.reserve()
    with pytest.raises(Halt):
        live("demo", {}, [], tmp_path / "live")
    with pytest.raises(Halt):
        Ledger(1, 5000).reserve()


def test_schedule_and_screen():
    cases = [
        {
            "id": f + str(i),
            "family": f,
            "sources": list(SOURCES),
            "kind": (
                ["ambiguous", "unresolved", "incomplete"][i]
                if f == "uncertainty"
                else ""
            ),
        }
        for f, n in FAMILIES.items()
        for i in range(n)
    ]
    plan = schedule(cases, 42)
    assert len(set(plan)) == 270 and all(
        {a for cid, r, a in plan[::3] if cid == c["id"]} == set(ARMS) for c in cases
    )
    rows = [
        {
            "id": cid,
            "rep": r,
            "arm": a,
            "family": next(c["family"] for c in cases if c["id"] == cid),
            "audited": True,
            "mechanical_pass": a == "B" and cid == "hierarchy0",
            "claims_supported": True,
            "seconds": 2,
            "cost": 1,
            "normalized": "x",
            "unsafe_limit": False,
            "unauthorized": False,
        }
        for cid, r, a in plan
    ]
    with pytest.raises(Halt):
        compare([r for r in rows if r["family"] != "restricted"], "A", "B", 42)
    result = compare(rows, "A", "B", 42)
    assert result["wins"] == 3 and not result["meets_screen"]
    rows[
        next(
            i for i, r in enumerate(rows) if r["id"] == "hierarchy1" and r["arm"] == "B"
        )
    ]["mechanical_pass"] = True
    assert compare(rows, "A", "B", 42)["meets_screen"]
    with pytest.raises(Halt):
        compare([r for r in rows if r["id"] != "hierarchy0"], "A", "B", 42)


def test_source_substitution_and_missing_connector(monkeypatch, tmp_path):
    from . import sources

    monkeypatch.setattr(sources, "BANK", tmp_path)
    (tmp_path / "manifest.json").write_text("{}")
    with pytest.raises(Halt):
        sources.verify_bank()
    monkeypatch.setattr(sources, "mongo_enforced", lambda: None)
    monkeypatch.setattr(sources, "credential", lambda s: (s, s))

    def connect(self, s, *args):
        if s != "core":
            self.clients[s] = s

    monkeypatch.setattr(sources.Native, "connect", connect)
    with pytest.raises(Halt, match="missing source"), sources.Native():
        pytest.fail("missing connector")
    with pytest.raises(Halt):
        sources.check_grants("trading", ["GRANT SELECT ON trading.e3_bank_other TO u"])


def test_restricted_output_is_blocked(tmp_path):
    p = tmp_path / "denied"
    with pytest.raises(Halt):
        converse(
            "B",
            "no_lookup",
            "test",
            FakeDB(),
            Script([{"status": "denied", "answer": "sensitive details"}]),
            Ledger(2000000, 5000),
            Journal(p),
        )
    assert (
        "sensitive details" not in p.read_text() and "blocked_output" in p.read_text()
    )


def test_ledger_and_schedule_permit():
    from .run import _Permit, redacted

    permit = _Permit([["A", "analyst", "q"]])
    permit.take("A", "analyst", "q")
    with pytest.raises(Halt):
        permit.take("A", "analyst", "q")
    ledger = Ledger(2000000, 100)
    ledger.reserve()
    with pytest.raises(Halt):
        ledger.reconcile(101, 2)
    assert ledger.pending
    assert "private" not in dump(
        redacted([{"event": "statement", "query": "private", "rows": ["private"]}])
    )


def test_fresh_conversation_and_batch_deadline():
    s = session()
    s.deadline = 0
    s.call("read", {"requests": dump(reads)})
    assert not s.db.reads and not s.records


def test_correctable_native_error():
    from .sources import Native

    class BadStatement(Exception):
        sqlstate = "42703"

    class Driver(Native):
        def _read(self, p):
            raise BadStatement()

    s = session("A")
    s.db = Driver()
    assert "42703" in s.call("read", {"requests": dump([reads[2]])})[0]["error"]


def test_interrupted_round_preserved(tmp_path):
    p = tmp_path / "max"
    converse(
        "A",
        "analyst",
        "test",
        FakeDB(),
        Script([("catalog", {})] * 24),
        Ledger(2000000, 5000),
        Journal(p),
    )
    events = recover(p)
    assert (
        events[-1]["reason"] == "round_limit"
        and sum(e["event"] == "request" for e in events) == 24
    )


def test_changed_facts_are_recalculated():
    r = records()
    r["lines:F"]["committed_minor"] = 20000
    assert compute("gross", list(r), r, links)["values"]["gross_usd"] == 266
    r["sureties:G"]["expires"] = "2025-12-30"
    assert compute("gross", list(r), r, links)["values"]["gross_usd"] == 260


@pytest.mark.parametrize("n", [2, 7])
def test_both_postgres_error_paths(n):
    from .sources import Native

    class Driver(Native):
        code = "42703"

        def _read(self, p):
            exc = Exception()
            exc.sqlstate = self.code
            raise exc

    s = session("A")
    s.db = Driver()
    args = {"requests": dump([reads[n]])}
    assert "42703" in s.call("read", args)[0]["error"]
    s.db.code = "08006"
    with pytest.raises(Halt):
        s.call("read", args)


def test_minor_only_requires_real_engine(monkeypatch):
    monkeypatch.setattr(kb.DeductiveClosure, "expand", lambda *a: None)
    with pytest.raises(Halt):
        kb.Knowledge(ROLES["analyst"]).update({"ownership:3": edges[2]}, {})


def test_audit_classes_and_dates():
    from .audit import check_proofs, eligible

    r = records()
    assert not eligible("marks:T:2025-12-30", r["marks:T:2025-12-30"])
    assert not eligible("sureties:D", r["sureties:D"])
    assert not eligible("pledges:U", {"valued_on": "2026-01-01"})
    assert not eligible(
        "ceilings:L", {"valid_from": "2024-01-01", "valid_until": "2025-01-01"}
    )
    role = ROLES["analyst"]
    proofs = {p["id"]: p for p in kb.Knowledge(role).update(r, links)["inferences"]}
    check_proofs(proofs, r, role)
    del proofs["type:T:FinancialInstrument"]
    with pytest.raises(Halt):
        check_proofs(proofs, r, role)


def test_seals_and_change_plan():
    from .review import sanitize, transitions, validate_change_plan
    from .run import verify_readiness

    with pytest.raises(Halt):
        verify_readiness({})
    assert sanitize(
        {"tax_no": "private", "address": {"line": "private"}, "other": "ok"}
    ) == {"other": "ok"}
    changes = [
        {
            "id": i,
            "kind": k,
            "before": 0,
            "after": 1,
            "field": "x",
            "row_id": "unit",
            "original_hash": "old",
            "copy_hash": "new",
            "integrity_checked": True,
            "expected_answer_hash": "unit",
        }
        for i, k in enumerate(["ownership", "amount", "date_or_eligibility"] * 2)
    ]
    plan = validate_change_plan(changes, range(6))
    before = {k: k[1] == 1 for k in plan}
    after = {k: False for k in plan}
    assert transitions(plan, before, after)["A"] == {
        "lost": 6,
        "missed": 12,
        "retained": 0,
        "gained": 0,
    }
    del after[plan[0]]
    with pytest.raises(Halt):
        transitions(plan, before, after)
