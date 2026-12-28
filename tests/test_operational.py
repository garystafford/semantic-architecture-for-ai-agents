"""Offline faults in the publication protocol, temporal selection and entitlement checks."""

import json
import sqlite3
from contextlib import closing
from types import SimpleNamespace

import pytest

from harbor import change_worker, directory, operational
from harbor.contract import OPEN
from harbor.edition import RESTRICTED
from harbor.planner import Plan
from harbor.service import Denied, Service


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("HC16_HOME", str(tmp_path))
    monkeypatch.delenv("HARBOR_DOCKER", raising=False)
    monkeypatch.setenv("HARBOR_OPERATIONAL", "1")
    for key in ("control", "heartbeat", "access"):
        (tmp_path / key).mkdir()
    (tmp_path / "heartbeat/clock").write_text("2026-01-31T12:00:00Z")
    return tmp_path


def notice():
    return {
        "source": "kyc",
        "pos": 1,
        "change": "transfer",
        "target": "EC",
        "revision": "deal",
        "event": "sale",
        "replaces": "",
        "values": {"holder": "D", "investee": "C"},
        "recorded": "2026-01-01T11:00:00Z",
        "effective": "2026-01-02",
        "end": OPEN,
    }


@pytest.mark.parametrize("point", ["graph", "index", "activation"])
def test_recover(point, env, monkeypatch):
    notices = [notice()]
    monkeypatch.setattr(change_worker, "journal", lambda *_: notices)

    class Graph:
        def __init__(self):
            self.triples = set()

        def post(self, _url, headers):
            self.triples.add(tuple(sorted(headers.items())))
            return SimpleNamespace(raise_for_status=lambda: None)

    graph = Graph()

    def write():
        change_worker.publish(
            graph,
            {"X-Graph-Release": "v7"},
            "demo",
            "kyc",
            SimpleNamespace(manifest={"generation": "A"}),
            True,
        )

    original = change_worker.replace

    def interrupt(path, data):
        if point == "graph" and path.suffix == ".revision":
            raise OSError("graph")
        if point == "index" and path.suffix == ".json":
            raise OSError("index")
        original(path, data)
        if point == "activation" and path.suffix == ".json":
            raise OSError("activation")

    with monkeypatch.context() as m:
        m.setattr(change_worker, "replace", interrupt)
        with pytest.raises(OSError, match=point):
            write()
    require_visible = point == "activation"
    assert bool(operational.checkpoint("demo", "kyc")["pos"]) == require_visible
    write()
    assert directory.read_index("demo", "kyc", "A", "v7", 1) == notices
    with pytest.raises(ValueError, match="pending"):
        directory.read_index("demo", "kyc", "A", "wrong", 1)
    graph.triples.clear()
    write()
    write()
    assert len(graph.triples) == 1
    notices[0]["target"] = "different"
    with pytest.raises(ValueError, match="restore"):
        write()


def test_control_intervals():
    initial = [
        {
            "holder": "A",
            "edge": "EC",
            "valid_from": "2020-01-01",
            "valid_until": OPEN,
            "recorded": "2020-01-01T00:00:00Z",
        }
    ]
    correction = notice() | {
        "event": "later",
        "replaces": "sale",
        "effective": "2025-12-30",
        "end": "2026-01-31",
        "recorded": "2026-01-03T10:00:00Z",
    }
    rows = operational.overlay(initial, [notice(), correction], "edge", ["holder"])
    assert [(r["holder"], r["valid_from"], r["valid_until"]) for r in rows] == [
        ("A", "2020-01-01", "2025-12-29"),
        ("D", "2025-12-30", "2026-01-31"),
        ("A", "2026-02-01", OPEN),
    ]
    with pytest.raises(ValueError, match="broken correction"):
        operational.revisions([correction])


def test_instant():
    assert operational.instant("2026-01-31T20:00:00Z") == operational.stamp(
        "2026-01-31T15:00:00-05:00"
    )
    assert operational.instant("2026-01-31T20:00:00Z") < operational.stamp(
        "2026-01-31T20:00:00.1Z"
    )


def test_no_confused_clock(env):
    for kwargs in [{"cutoff": "2026-02-01T00:00:00Z"}, {"reporting": "current"}]:
        p = Plan(
            release="demo",
            source="groups",
            as_of="2025-12-31",
            interpretation="Check groups",
            **kwargs,
        )
        with pytest.raises(ValueError), operational.pin(p):
            pass


def test_summary_approval(env):
    cohort = [f"group{i}" for i in range(max(10, RESTRICTED["disclosure"]["minimum"]))]
    path = env / "access/permissions.json"
    path.write_text('{"refresh":[]}')
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("create table releases(audience,cohort,measure,version,stamp)")

        def publish(key, ids=cohort):
            Service.disclosure(None, db, ids, key, "A")

        publish("old")
        with pytest.raises(Denied):
            publish("new")
        rule = {
            "audience": RESTRICTED["disclosure"]["audience"],
            "members": cohort,
            "previous": "old",
            "next": "new",
            "version": "A",
            "opens": "2026-01-30",
            "expires": "2026-02-01",
        }
        path.write_text(json.dumps({"refresh": [rule]}))
        publish("new")
        with pytest.raises(Denied):
            publish("new", cohort[1:] + ["replacement"])


def test_owned_grain(env):
    p = Plan(
        release="h16v5port2",
        source="facility_capacity",
        as_of="2025-12-31",
        interpretation="Totals by currency",
        select={"ccy": "$currency", "x": "$commitment_minor"},
        group_by=["ccy"],
        measures={"total": ["sum", "x"], "average": ["avg", "x"]},
    )
    assert Plan.model_validate_json(p.model_dump_json()) == p


def test_worker_projection_hides_financial_and_actor_data():
    row = notice() | {
        "change": "post",
        "values": {"delta": 1000},
        "source": "core",
        "operation": "",
        "participants": [],
        "actor": "operator",
    }
    public = operational.projected(row)
    assert (
        "values" not in public
        and "actor" not in public
        and "delta" not in json.dumps(public)
    )


def test_repricing_never_double_counts_existing_commitment(env):
    line = {
        "facility": "FC",
        "committed": 300000000,
        "spread_bp": 120,
        "valid_from": "2025-01-01",
        "valid_until": OPEN,
        "recorded": "2025-01-01T12:00:00Z",
    }
    amendment = line | {
        "spread_bp": 165,
        "valid_from": "2026-01-03",
        "recorded": "2026-01-03T10:00:00Z",
    }
    for day, cutoff, expected in [
        ("2025-12-31", "2026-01-03T11:00:00Z", line),
        ("2026-01-03", "2026-01-03T09:59:59Z", line),
        ("2026-01-03", "2026-01-03T10:00:00Z", amendment),
    ]:
        assert operational.instrument_versions(
            "lines",
            [line, amendment],
            {"day": day, "cutoff": operational.stamp(cutoff)},
        ) == [expected]


def test_followup_inherits_cutoff(env):
    plan = Plan(
        release="demo",
        source="groups",
        as_of="2026-01-31",
        reporting="current",
        interpretation="View groups",
    )
    summary = {"cutoff": operational.stamp("2026-01-31T09:30:00Z")}
    child = operational.follow_up(plan, plan, summary)
    assert child.reporting == "reconstructed" and child.cutoff == summary["cutoff"]
    with pytest.raises(ValueError, match="fresh report"):
        operational.follow_up(
            plan.model_copy(update={"cutoff": "2026-01-31T11:00:00Z"}), plan, summary
        )


def test_session_proofs(monkeypatch):
    from harbor import session

    monkeypatch.setattr(session.time, "time", lambda: 1000)
    proof = session.issue("token", "original")
    who = proof.split(".")[0]
    keys = {who: "token"}
    assert session.verify(proof, "original", keys) == who
    assert not session.verify(proof, "new", keys)
    assert not session.verify("token", "original", keys)
    assert not session.verify(proof, "original", {})
    monkeypatch.setattr(session.time, "time", lambda: 1121)
    assert not session.verify(proof, "original", keys)


def test_reconciled_ledger_across_packets(tmp_path):
    from harbor.ledger import AccountEntries

    row = {"account": "A", "seq": 1, "recorded": "2025-09-01T11:00:00Z", "delta": 3}
    with closing(AccountEntries(tmp_path, "2025-12-31", "2025-12-31")) as records:
        records.extend([row, row | {"account": "B"}])
        later = row | {"recorded": "2025-11-01T11:00:00Z", "delta": 4}
        records.extend([later, row | {"seq": 2}])
        assert records["A"] == [later, row | {"seq": 2}]
        assert records["B"] == [row | {"account": "B"}]
        assert records["C"] == []
    assert not list(tmp_path.iterdir())


def test_private_install(tmp_path):
    import shutil
    import stat
    import subprocess
    from pathlib import Path

    (tmp_path / "deployment").mkdir()
    for path in ("deployment/operational", ".env.example"):
        shutil.copy(Path(__file__).resolve().parents[1] / path, tmp_path / path)
    command = ["sh", "deployment/operational", "init"]
    subprocess.run(command, cwd=tmp_path, check=True)
    profile = tmp_path / ".env"
    assert stat.S_IMODE(profile.stat().st_mode) == 0o600
    data = profile.read_text()
    secrets = {
        line.partition("=")[2] for line in data.splitlines() if "_PASSWORD=" in line
    }
    assert len(secrets) == 5 and all(len(s) == 64 for s in secrets)
    assert "HC16_PAID_ENABLED=0" in data
    assert subprocess.run(command, cwd=tmp_path, check=False).returncode != 0
    assert profile.read_text() == data


def test_source_progress_requires_independent_confirmation(env):
    from scripts.progress import completeness

    path = env / "receipts/demo/core"
    path.mkdir(parents=True)
    db = SimpleNamespace(manifest={})
    assert completeness("demo", "core", db, []) == operational.clock()
    (path / "complete-through").write_text("2026-01-31T08:00:00Z")
    assert completeness("demo", "core", db, []) < operational.clock()
    (path / "pending").touch()
    assert not completeness("demo", "core", db, [])


def test_followup_blocks_another_change_at_the_same_instant(env, monkeypatch):
    plan = Plan(
        release="demo",
        source="groups",
        as_of="2026-01-31",
        interpretation="Follow-up",
        parent_ticket="prior",
    )
    monkeypatch.setattr(operational, "read_cut", lambda *args: ({"core": 2}, []))
    marker = operational.parent_cut.set({"core": 1})
    try:
        with pytest.raises(ValueError, match="refresh required"), operational.pin(plan):
            pass
    finally:
        operational.parent_cut.reset(marker)


def test_access_files_fail_closed_and_isolate_sessions(env, monkeypatch):
    from harbor import service
    from harbor.service import access_file

    monkeypatch.setattr(service.time, "sleep", lambda _: None)
    path = env / "access" / "permissions.json"
    path.write_text("{")
    with pytest.raises(Denied):
        access_file()
    path.unlink()
    with pytest.raises(Denied):
        access_file()
    path.write_text('{"revoked":[],"grants":{"A":"analyst","B":"analyst"}}')
    assert access_file()["grants"]["B"] == "analyst"
    (env / "access" / "suspended").mkdir()
    (env / "access" / "suspended" / "A").touch()
    (env / "grants.json").write_text("{}")
    stub = SimpleNamespace(credentials=env)
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("create table revoked(owner text)")
        with pytest.raises(Denied):
            Service.current(stub, db, "A")
        assert Service.current(stub, db, "B") == "analyst"


@pytest.mark.parametrize(
    "age,through,done,coverage,publication",
    [
        (2, "2026-01-31", 1, "current", "synced"),
        (2, "2026-01-30", 1, "delayed", "synced"),
        (2, "2026-01-31", 0, "current", "pending"),
        (60, "2026-01-31", 1, "unknown", "unknown"),
    ],
)
def test_workspace_signal(env, monkeypatch, age, through, done, coverage, publication):
    from harbor.operations import source_snapshot

    monkeypatch.setenv("HARBOR_MAX_DELAY", "15")
    entry = notice() | {
        "operation": "",
        "participants": [],
        "instruction": {"actor": "private"},
    }
    directory.stage(
        env / "control", "demo", "kyc", [operational.projected(entry)][:done], "A", "g"
    )
    receipt = env / "receipts/demo/kyc"
    receipt.mkdir(parents=True)
    (receipt / "1").write_text(json.dumps(entry))
    (env / "heartbeat/demo-kyc").write_text(
        json.dumps(
            {
                "ts": 100 - age,
                "generation": "A",
                "ready": True,
                "pos": 1,
                "through": through + "T12:00:00Z",
            }
        )
    )
    (env / "control/demo-kyc.json").write_text(
        json.dumps(
            {
                "generation": "A",
                "pos": done,
                "changes": [operational.projected(entry)][:done],
            }
        )
    )
    row, events = source_snapshot("demo", "kyc", "A", "g", operational.clock(), 100)
    assert row["coverage"] == coverage
    assert row["publication"] == publication
    assert len(events) == 1 and events[0]["processed"] == bool(done)
    assert not {"instruction", "values", "actor", "participants"} & events[0].keys()
    assert (
        source_snapshot("demo", "kyc", "A", "wrong", operational.clock(), 100)[0][
            "publication"
        ]
        == "unknown"
    )
    assert (
        source_snapshot("demo", "kyc", "other", "g", operational.clock(), 100)[1] == []
    )
    (receipt / "1").unlink()
    assert (
        source_snapshot("demo", "kyc", "A", "g", operational.clock(), 100)[0][
            "publication"
        ]
        == "unknown"
    )


def test_workspace_isolates_reports_and_hides_inputs():
    from harbor.operations import activity

    with closing(sqlite3.connect(":memory:")) as c:
        c.execute(
            "create table jobs(owner,session,role,version,expiration,state,channel,done,n,plan)"
        )
        for who, sid, release, role in [
            ("mine", "tab", "demo", "analyst"),
            ("other", "tab", "demo", "analyst"),
            ("mine", "tab", "demo", "combined"),
            ("mine", "other", "demo", "analyst"),
            ("mine", "tab", "other", "analyst"),
        ]:
            plan = json.dumps(
                {
                    "source": "parties",
                    "as_of": "2025-12-31",
                    "release": release,
                    "where": "private",
                }
            )
            c.execute(
                "insert into jobs values(?,?,?,?,1e12,'running','REST',2,3,?)",
                (who, sid, role, "v", plan),
            )
        assert activity(c, "mine", "tab", "analyst", "v", "demo") == [
            {
                "report": "parties",
                "as_of": "2025-12-31",
                "state": "running",
                "channel": "REST",
                "verified": 2,
                "total": 3,
            }
        ]
        assert activity(c, "mine", "tab", "analyst", "v2", "demo") == []


@pytest.mark.parametrize(
    "role,release",
    [("relationship", "demo"), ("aggregate", "demo"), ("analyst", "elsewhere")],
)
def test_operations_permissions(env, role, release):
    svc = Service.__new__(Service)
    svc.authorize = lambda headers: ("who", role, "tab")
    svc.rt = SimpleNamespace(check=lambda: None)
    svc.domains = lambda _: ["demo"]
    with pytest.raises(Denied):
        svc.call({}, "operations", {"release": release}, "REST")


@pytest.mark.parametrize("channel", ["REST", "MCP"])
def test_workspace_has_one_book_and_rejects_out_of_scope_calls(env, monkeypatch, channel):
    import asyncio

    from demo.analyst import Client, WorkspaceClient, ask

    calls = []
    catalog = {
        "releases": ["sample", "bank"],
        "credit_releases": ["bank"],
        "populations": {"bank": "corporate", "sample": "corporate"},
        "months": ["2026-01-31"],
    }

    async def send(self, op, args):
        calls.append(op)
        if op == "discover":
            return catalog
        if op == "documents":
            return {"documents": [
                {"release": "sample", "document": "old"},
                {"release": "bank", "document": "current"},
            ]}
        return {"ticket": "allowed"}

    monkeypatch.setattr(Client, "_send", send)
    client = WorkspaceClient(channel=channel, bearer="fixture", portfolio="bank")

    def call(op, **args):
        return asyncio.run(client.call(op, **args))

    for args in ({}, {"source": "groups"}):
        discovered = call("discover", **args)
        assert discovered["releases"] == discovered["credit_releases"] == ["bank"]
        assert discovered["populations"] == {"bank": "corporate"}
    assert catalog["releases"] == ["sample", "bank"]
    assert call("documents")["documents"] == [{"release": "bank", "document": "current"}]
    for op, args in [
        ("find", {"name": "sample"}),
        ("query", {"plan": {"release": "sample"}}),
        ("operations", {"release": "sample"}),
        ("issued", {"document": "old"}),
    ]:
        assert "error" in call(op, **args)
        assert op not in calls
    with pytest.raises(ValueError, match="choose a release"):
        asyncio.run(ask(client, "Show balances", "sample", "2026-01-31"))
    assert call("issued", document="current")["ticket"] == "allowed"
    assert call("query", plan={"release": "bank"})["ticket"] == "allowed"
    catalog["credit_releases"] = []
    assert "error" in call("discover")
