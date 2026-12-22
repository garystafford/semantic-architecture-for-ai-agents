"""No Docker, model, evaluation labels or production snapshots required."""

import json
import sqlite3
from types import SimpleNamespace

import pytest

pytest.importorskip("mcp")
from fastapi.testclient import TestClient

from esi.agent import ask
from esi.harbor.api import create_app
from esi.harbor.client import RemoteBank
from esi.harbor.finance import summarize, validate_rows
from esi.harbor.graph import paths
from esi.harbor.operations import Denied
from esi.harbor.release import disposition, reconcile, rows
from esi.harbor.source import DAY
from esi.semantic import SemanticBank, node

ROOT = "K0123456789ABCDEF"
NAME = "Restricted Holdings"


def test_publication_reconciles_all_keys_and_values():
    db = sqlite3.connect(":memory:")
    db.executescript(
        """CREATE TABLE records(t,k,kyc); CREATE TABLE links(d,id,party,reason,status);"""
    )
    for k in ["a", "b"]:
        db.execute(
            "INSERT INTO records VALUES ('parties',?,?)",
            (
                k,
                json.dumps(
                    {
                        "_id": k,
                        "legal_name": k,
                        "jurisdiction": "GB",
                        "industry": "Energy",
                        "registration": "00099",
                        "is_parent": k == "a",
                        "aliases": [],
                    }
                ),
            ),
        )
        db.execute(
            "INSERT INTO links VALUES ('customers',?,?,'verified','matched')", (k, k)
        )
    edge = {
        "_id": "E1",
        "holder": "a",
        "investee": "b",
        "valid_from": DAY,
        "valid_until": DAY,
        "right": "control",
        "stake_bp": 5001,
    }
    db.execute("INSERT INTO records VALUES ('ownership','E1',?)", (json.dumps(edge),))
    assert disposition(edge) == "active"
    assert disposition({**edge, "valid_until": "", "right": "minority"}) == "minority"
    assert (
        disposition({**edge, "valid_from": "2024-01-01", "valid_until": "2025-12-30"})
        == "expired"
    )
    items = list(rows(db))
    reconcile(db, items)
    for i in [2, 3]:
        with pytest.raises(ValueError):
            reconcile(db, items[:i] + items[i + 1 :])
    items[3][1]["party"], items[4][1]["party"] = "b", "a"
    with pytest.raises(ValueError):
        reconcile(db, items)
    db.close()


def test_paths_only_explain():
    edges = [{"_id": a + b, "holder": a, "investee": b} for a, b in ["ab", "ac", "bc"]]
    assert paths("a", set("abc"), edges)["c"] == [["ac"], ["ab", "bc"]]
    with pytest.raises(ValueError):
        paths("a", set("ab"), edges)
    with pytest.raises(ValueError):
        paths("a", set("abcd"), edges)


def test_missing_limit_and_invalid_fx():
    fx = {"rate_date": DAY, "ccy": "USD", "usd_per_10000": 10000}
    with pytest.raises(ValueError):
        validate_rows("fx", [fx, fx])
    from esi.data import generate

    data = generate(1)
    data["risk"]["limits"] = []
    root = data["kyc"]["entities"][0]["registry"]
    bank = SemanticBank(data, inferred_scope=(root, {root}))
    assert bank.analyze(str(node("entity", root)))["entities"] == [
        bank.names[bank.entity(root)]
    ]
    extra = {
        "member_ids": [root],
        "ratings": {},
        "exceptions": [{"reason": "missing_current_limit"}],
        "as_of": DAY,
        "excluded_relationships": [],
    }
    out = summarize(bank, extra, root, 0)
    assert out["status"] == "missing_current_limit" and out["limit_breach_usd"] is None
    assert "exposure_usd" in out
    extra["exceptions"].append({"reason": "unresolved"})
    out = summarize(bank, extra, root, 0)
    assert "matched_subtotal_usd" in out and "exposure_usd" not in out


class Fake:
    key = "v1"

    def __init__(self, path):
        self.audit = path
        self.engine = self
        self.graph = SimpleNamespace(client=SimpleNamespace(close=lambda: None))
        self.revoked = set()
        self.calls = []

    def authenticate(self, h):
        who = h.get("authorization")
        if (
            who not in {"analyst", "aggregate", "second", "reviewer"}
            or who in self.revoked
        ):
            raise Denied()
        return (
            who,
            h["x-interaction"],
            {
                "role": "analyst" if who == "second" else who,
                "roots": [ROOT],
                "compute": True,
                "project": who != "aggregate",
            },
        )

    def lookup(self, roots, query, audit):
        self.calls.append("lookup")
        return [{"_id": ROOT, "legal_name": NAME, "jurisdiction": "GB"}]

    def recheck(self, selections, audit):
        self.calls.append("recheck")

    def analyze(self, root, haircut, audit):
        self.calls.append("analyze")
        audit["identities"] = ["private"]
        return {
            "status": "resolved_scope",
            "group": NAME,
            "risk_limit_usd": 250,
            "exposure_usd": {"gross_commitment_exposure": 322},
            "evidence": [],
        }


@pytest.fixture
def client(tmp_path):
    rt = Fake(tmp_path)
    with TestClient(
        create_app(rt), headers={"authorization": "analyst", "x-interaction": "one"}
    ) as c:
        yield c, rt


def mcp(c, op, **params):
    res = c.post(
        "/mcp",
        json={
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": op, "arguments": params},
        },
        headers={"accept": "application/json, text/event-stream"},
    )
    if res.status_code != 200:
        return {"status_code": res.status_code}
    data = res.json()["result"]
    assert not data["isError"], data
    values = [json.loads(v["text"]) for v in data["content"]]
    return values if op == "find_entities" else values[0]


def test_both_transports(client):
    c, rt = client
    for role in ["analyst", "aggregate"]:
        c.headers["authorization"] = role
        q = NAME if role == "analyst" else "authorized group"
        found = c.get("/v1/entities", params={"query": q}).json()
        other = mcp(c, "find_entities", query=q)
        rest = c.post(
            "/v1/exposure/analyze", json={"group_id": found[0]["entity_id"]}
        ).json()
        tool = mcp(c, "analyze_exposure", group_id=other[0]["entity_id"])
        if role == "analyst":
            for report in [rest, tool]:
                ref = report.pop("analysis_ref")
                assert c.get("/v1/review/" + ref).status_code == 403
            assert tool == rest
            args = {
                "analysis_ref": ref,
                "additional_usd": 50,
                "proposed_limit_usd": 350,
            }
            projection = mcp(c, "project_credit", **args)
            assert projection == c.post("/v1/credit/project", json=args).json()
            assert projection["projected_excess_usd"] == 22
            assert c.get(
                "/v1/review/" + ref, headers={"authorization": "reviewer"}
            ).json()["identities"] == ["private"]
        else:
            assert NAME not in str([rest, tool, found, other])
            for report in [rest, tool]:
                assert set(report) == {"evidence_ref", "total_usd", "status"}
                assert report["total_usd"] == 322
            assert mcp(c, "project_credit", **args)["status_code"] == 403
            assert c.post("/v1/credit/project", json=args).status_code == 403
    prior = list(rt.calls)
    c.headers["authorization"] = "denied"
    assert c.get("/v1/entities?query=x").status_code == 403
    assert mcp(c, "find_entities", query="x")["status_code"] == 403
    assert rt.calls == prior
    records = [json.loads(p.read_text()) for p in rt.audit.glob("*.json")]
    denied = [r for r in records if r["outcome"] == "denied" and "caller" not in r]
    assert {(r["transport"], r["operation"]) for r in denied} == {
        ("MCP", "authenticate"),
        ("REST", "find_entities"),
    }
    assert all("query" not in r and "native" not in r for r in denied)


def test_reference_binding(client):
    c, rt = client
    bank = RemoteBank(c)
    report = bank.analyze(bank.find(NAME)[0]["entity_id"], 0)
    args = {"analysis_ref": report["analysis_ref"], "additional_usd": 1}
    for headers in [{"authorization": "second"}, {"x-interaction": "two"}]:
        assert (
            c.post("/v1/credit/project", json=args, headers=headers).status_code == 403
        )
    rt.revoked.add("analyst")
    assert c.post("/v1/credit/project", json=args).status_code == 403
    rt.revoked.clear()
    rt.key = "v2"
    assert c.post("/v1/credit/project", json=args).status_code == 403
    rt.key = "v1"
    c.app.state.ops.clock = lambda: 10**15
    assert c.post("/v1/credit/project", json=args).status_code == 403


def test_model_and_export_are_restricted(client):
    c, _ = client
    c.headers["authorization"] = "aggregate"
    events = []

    def create(input, instructions, tools, **kwargs):
        assert NAME not in str((input, instructions, tools))
        assert len(tools) == 2
        if len(input) == 1:
            op, args = "find_entities", {"query": "authorized group"}
        elif len(input) == 3:
            op, args = (
                "analyze_exposure",
                {
                    "group_id": json.loads(input[-1]["output"])[0]["entity_id"],
                    "collateral_haircut_pct": 0,
                },
            )
        else:
            return SimpleNamespace(output=[], output_text=NAME)
        return SimpleNamespace(
            output=[
                SimpleNamespace(
                    type="function_call",
                    name=op,
                    call_id="call",
                    arguments=json.dumps(args),
                )
            ]
        )

    answer = ask(
        RemoteBank(c),
        NAME,
        "offline",
        context=NAME,
        emit=events.append,
        client=SimpleNamespace(responses=SimpleNamespace(create=create)),
    )
    assert (
        "$322" in answer
        and NAME not in str((events, answer))
        and ROOT not in str(events)
    )


def test_rollback_and_invalidation(tmp_path, monkeypatch):
    from esi.harbor import release
    from esi.harbor.source import digest

    release.settings(tmp_path)
    state = tmp_path / "state"
    monkeypatch.setattr(release, "release", lambda home, graph: {"graph": graph})
    for graph in ["a", "b"]:
        (tmp_path / graph).mkdir()
        (tmp_path / graph / "validated").write_text(graph)
        release.activate(state, release.prepare(tmp_path, graph))
    before = (state / "current").read_bytes()
    (state / (digest({"graph": "a"}) + ".revoked")).touch()
    with pytest.raises(ValueError):
        release.prepare(tmp_path, "a")
    assert (state / "current").read_bytes() == before
    key = release.prepare(tmp_path, "b")
    assert (state / "current").read_bytes() == before
    release.activate(state, key)
    assert (
        json.loads(before)["epoch"]
        != json.loads((state / "current").read_bytes())["epoch"]
    )


def test_invalid_inventories_and_fixed_inputs(client):
    from esi.harbor.finance import Reads
    from esi.harbor.source import digest

    db = sqlite3.connect(":memory:")
    db.execute("CREATE TABLE records(t,k,owner,bridge,h)")
    key = {
        "pledge_id": "X",
        "ccy": "USD",
        "appraised_minor": 200,
        "asset_type": "property",
        "valued_on": DAY,
    }
    db.execute("INSERT INTO records VALUES('pledges','X','X',NULL,?)", (digest(key),))
    reader = Reads(SimpleNamespace(name="bank", folder=None), db, {})
    reader.check("pledges", "pledge_id", ["X"], [key])
    for invalid in [[], [key, key], [{**key, "appraised_minor": 201}]]:
        with pytest.raises(ValueError):
            reader.check("pledges", "pledge_id", ["X"], invalid)
    db.close()
    c, rt = client
    bank = RemoteBank(c)
    ident = bank.find(NAME)[0]["entity_id"]
    for params in [
        {"group_id": ident, "as_of": DAY},
        {"group_id": ident, "collateral_haircut_pct": True},
    ]:
        assert c.post("/v1/exposure/analyze", json=params).status_code == 422
    assert rt.calls == ["lookup"]


def test_no_incomplete_projection_or_summary_leak(client):
    c, rt = client
    rt.analyze = lambda *args: {
        "status": "incomplete_review_required",
        "matched_subtotal_usd": {"gross_commitment_exposure": 100},
    }
    bank = RemoteBank(c)
    ref = bank.analyze(bank.find(NAME)[0]["entity_id"], 0)["analysis_ref"]
    assert (
        c.post(
            "/v1/credit/project", json={"analysis_ref": ref, "additional_usd": 1}
        ).status_code
        == 403
    )
    c.headers["authorization"] = "aggregate"
    assert c.get("/v1/entities?query=Restricted").status_code == 403
    group = mcp(c, "find_entities", query="authorized group")[0]["entity_id"]
    out = mcp(c, "analyze_exposure", group_id=group)
    assert out["total_usd"] is None and "100" not in str(out["total_usd"])


def test_live_harbor():
    """Opt in only after promotion. No model call or evaluator path in the service."""
    import os
    import secrets
    from pathlib import Path

    import httpx

    if os.getenv("HARBOR_LIVE") != "1":
        pytest.skip("requires running Harbor services")
    folder = Path(os.getenv("HARBOR_HOME", "output/harbor"))
    tokens = json.loads((folder / "tokens.json").read_text())

    def headers(role):
        return {
            "authorization": "Bearer " + tokens[role],
            "x-interaction": secrets.token_urlsafe(24),
            "x-service-key": (folder / "service").read_text().strip(),
        }

    with httpx.Client(
        base_url="http://127.0.0.1:8094",
        headers=headers("analyst"),
        trust_env=False,
        timeout=60,
    ) as c:
        assert c.get("/ready").status_code == 200
        bank = RemoteBank(c)
        group = bank.find("Meridian Global Holdings")[0]["entity_id"]
        result = bank.analyze(group, 0)
        bank.confirm(result)
        assert result["exposure_usd"] == {
            "drawn": 184200000,
            "undrawn": 72600000,
            "derivatives": 38400000,
            "guarantees": 26800000,
            "gross_commitment_exposure": 322000000,
        }
        assert (
            result["risk_limit_usd"] == 250000000
            and result["limit_breach_usd"] == 72000000
        )
        assert (
            bank.project(result, 50000000, 350000000)["projected_excess_usd"]
            == 22000000
        )
        review = c.get(
            "/v1/review/" + result["analysis_ref"], headers=headers("reviewer")
        ).json()
        assert {r["system"] for r in review["native"]} == {
            "core",
            "lending",
            "trading",
            "risk",
            "kyc",
        }
        assert review["sparql"][0]["dataset"] == "control" and len(review["paths"]) == 5
        assert len(review["active_policies"]) == 1
        assert {
            r["name"]: r["total_usd"]
            for r in result["by_company"]
            if r["control"] == "indirect"
        } == {"Meridian Components": 50000000, "Meridian Freight Services": 27000000}
        c.headers.update(headers("analyst"))
        selection = mcp(c, "find_entities", query="Meridian Global Holdings")
        assert selection[0]["entity_id"] == group
        tool = mcp(c, "analyze_exposure", group_id=selection[0]["entity_id"])
        assert {k: v for k, v in tool.items() if k != "analysis_ref"} == {
            k: v for k, v in result.items() if k != "analysis_ref"
        }
        assert (
            mcp(
                c,
                "project_credit",
                analysis_ref=tool["analysis_ref"],
                additional_usd=50000000,
                proposed_limit_usd=350000000,
            )["projected_usage_usd"]
            == 372000000
        )
        c.headers.update(headers("summary"))
        opaque = mcp(c, "find_entities", query="authorized group")[0]["entity_id"]
        restricted = mcp(c, "analyze_exposure", group_id=opaque)
        c.headers.update(headers("summary"))
        rest_id = bank.find("authorized group")[0]["entity_id"]
        for r in (restricted, bank.analyze(rest_id, 0)):
            assert (
                set(r) == {"total_usd", "status", "evidence_ref"}
                and r["total_usd"] == 322000000
            )
        c.headers.update(headers("denied"))
        assert c.get("/v1/entities?query=Meridian").status_code == 403
        assert mcp(c, "find_entities", query="Meridian")["status_code"] == 403


def test_service_answer_requires_confirmation(client):
    from esi.agent import LoopError

    c, _ = client
    made_up = SimpleNamespace(output=[], output_text="The limit is $900 million.")
    model = SimpleNamespace(responses=SimpleNamespace(create=lambda **kwargs: made_up))
    with pytest.raises(LoopError, match="No confirmed analysis"):
        ask(RemoteBank(c), NAME, "offline", client=model)
    incomplete = {
        "group": NAME,
        "status": "incomplete_review_required",
        "matched_subtotal_usd": {"gross_commitment_exposure": 17},
    }
    text = RemoteBank.render(incomplete, {"projected_usage_usd": 900})
    assert "$17" in text and "withheld" in text and "900" not in text


def test_regrant_does_not_restore_reference(tmp_path, monkeypatch):
    from pathlib import Path

    from esi.harbor.operations import Runtime

    rt = Fake(tmp_path)
    rt.service = "k" * 32
    rt.state = tmp_path / "state"
    rt.state.mkdir()
    rt.current = lambda: None
    rt.grants = {
        "analyst": rt.authenticate(
            {"authorization": "analyst", "x-interaction": "one"}
        )[2]
    }
    rt.authenticate = Runtime.authenticate.__get__(rt)
    original = Path.read_text
    monkeypatch.setattr(
        Path,
        "read_text",
        lambda p: (
            json.dumps({"analyst": "b" * 32})
            if str(p) == "/tokens.json"
            else original(p)
        ),
    )
    headers = {
        "authorization": "Bearer " + "b" * 32,
        "x-service-key": rt.service,
        "x-interaction": "i" * 32,
    }
    with TestClient(create_app(rt), headers=headers) as c:
        bank = RemoteBank(c)
        report = bank.analyze(bank.find(NAME)[0]["entity_id"], 0)
        args = {"analysis_ref": report["analysis_ref"], "additional_usd": 1}
        marker = rt.state / "analyst.denied"
        marker.touch()
        assert c.post("/v1/credit/project", json=args).status_code == 403
        marker.unlink()
        assert c.post("/v1/credit/project", json=args).status_code == 403
        assert mcp(c, "project_credit", **args)["status_code"] == 403


def test_version_check_rejects_changed_ownership():
    from esi.harbor.finance import Reads
    from esi.harbor.source import digest

    row = {
        "_id": "edge",
        "holder": ROOT,
        "investee": "child",
        "right": "control",
        "stake_bp": 7000,
        "valid_from": "2024-01-01",
        "valid_until": "",
    }
    db = sqlite3.connect(":memory:")
    db.execute("CREATE TABLE records(t,k,owner,bridge,h)")
    db.execute(
        "INSERT INTO records VALUES('ownership','edge',?,NULL,?)", (ROOT, digest(row))
    )
    rows = [row]
    reader = Reads(
        SimpleNamespace(name="bank", folder=None, read=lambda *a: rows), db, {}
    )
    check = [("ownership", "holder", [ROOT])]
    reader.verify_inputs(check)
    rows.append({**row, "_id": "extra"})
    with pytest.raises(ValueError, match="ownership"):
        reader.verify_inputs(check)
    db.close()


@pytest.mark.parametrize("failure", ["probe", "startup", "revoked"])
def test_failed_deploy_never_leaves_candidate_active(tmp_path, monkeypatch, failure):
    from esi.harbor import release
    from scripts import harbor_deploy as deploy

    release.settings(tmp_path)
    state = tmp_path / "state"
    graph = tmp_path / "test-id"
    graph.mkdir()
    (graph / "validated").write_text("test-id")
    manifest = {"graph": "test-id", "build": 1}
    monkeypatch.setattr(release, "release", lambda *args: manifest)
    old = release.prepare(tmp_path, "test-id")
    release.activate(state, old)
    original = (state / "current").read_bytes()
    manifest["build"] = 2
    calls = []

    def compose(*args, **kwargs):
        calls.append(args)
        if args[0] == "ps":
            return "container"
        if args[0] == "run" and failure == "probe":
            raise RuntimeError("probe failed")

    def ready():
        if (state / "current").read_bytes() != original:
            if failure == "revoked":
                (state / (old + ".revoked")).touch()
            raise RuntimeError("startup failed")

    monkeypatch.setattr(deploy, "compose", compose)
    monkeypatch.setattr(deploy, "wait_ready", ready)
    monkeypatch.setattr(
        deploy.subprocess, "check_output", lambda *a, **kw: "old_image old_tag"
    )
    monkeypatch.setattr(
        deploy.subprocess, "run", lambda cmd, **kw: calls.append(tuple(cmd))
    )
    with pytest.raises(RuntimeError, match="failed"):
        deploy.deploy(tmp_path, "test-id")
    if failure == "revoked":
        assert not (state / "current").exists()
        assert calls[-1] == ("stop", "semantic")
    else:
        assert (state / "current").read_bytes() == original
        if failure == "startup":
            assert ("docker", "image", "tag", "old_image", "old_tag") in calls
            assert "--force-recreate" in calls[-1]
