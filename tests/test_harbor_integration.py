"""Opt-in offline contract test. Real Jena and resolution index, generated native fixtures."""

import base64
import json
import os
import subprocess
from contextlib import contextmanager
from pathlib import Path

import pytest

pytest.importorskip("mcp")
import httpx
from fastapi.testclient import TestClient

from esi.enterprise.synthetic import group
from esi.harbor.api import create_app
from esi.harbor.client import RemoteBank
from esi.harbor.finance import Engine
from esi.harbor.graph import Fuseki
from esi.harbor.operations import Runtime
from esi.harbor.source import HERE, verify_bank


@pytest.mark.skipif(
    not os.getenv("HARBOR_TEST_TDB"), reason="requires a closed local TDB2 copy"
)
def test_jena_financial_contract(tmp_path, monkeypatch):
    folder = Path(os.environ["BANK_DIR"])
    verify_bank(folder)
    records = group(0)[0]

    @contextmanager
    def native_fixture(db):
        db.read = lambda t, f=None, v=None: (
            r for r in records[t] if not f or r[f] in v
        )
        yield db

    def reject_embedded(*args):
        pytest.fail("Python membership")

    monkeypatch.setattr("esi.enterprise.report.ownership", reject_embedded)
    monkeypatch.setattr("esi.harbor.finance.Bank.open", native_fixture)

    cp = os.pathsep.join(["output/fuseki.jar", str(tmp_path)])
    subprocess.run(
        [
            "javac",
            "-cp",
            cp,
            "-d",
            str(tmp_path),
            "harbor/Harbor.java",
            "tests/HarborProbe.java",
        ],
        check=True,
    )
    with subprocess.Popen(
        ["java", "-Xmx2600m", "-cp", cp, "HarborProbe", os.environ["HARBOR_TEST_TDB"]],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    ) as proc:

        def query(url, data):
            dataset = url.split("/")[1]
            proc.stdin.write(
                dataset + " " + base64.b64encode(data["query"].encode()).decode() + "\n"
            )
            proc.stdin.flush()
            for line in proc.stdout:
                if line.startswith("RESULT "):
                    return httpx.Response(
                        200,
                        headers={"X-Graph-Release": os.environ["GRAPH_ID"]},
                        request=httpx.Request("POST", "http://test"),
                        json=json.loads(base64.b64decode(line.split()[1])),
                    )
            pytest.fail("No Jena response")

        graph = Fuseki(os.environ["GRAPH_ID"], "test")
        monkeypatch.setattr(graph.client, "post", query)
        try:
            graph.ready()
            rt = Runtime.__new__(Runtime)
            rt.key = "offline"
            rt.audit = tmp_path
            rt.graph = graph
            grant = json.loads((HERE / "grants.json").read_text())["analyst"]
            rt.authenticate = lambda headers: ("analyst", "one", grant)
            rt.engine = Engine(
                graph, folder, Path("output/harbor/extract/inventory.sqlite"), {}
            )
            with TestClient(create_app(rt)) as c:
                bank = RemoteBank(c)
                root = bank.find("Meridian Global Holdings")[0]
                report = bank.analyze(root["entity_id"], 0)
                bank.confirm(report)
                assert report["status"] == "resolved_scope"
                assert report["exposure_usd"] == {
                    "drawn": 184200000,
                    "undrawn": 72600000,
                    "derivatives": 38400000,
                    "guarantees": 26800000,
                    "gross_commitment_exposure": 322000000,
                }
                assert report["limit_breach_usd"] == 72000000
                assert {
                    r["name"]: r["total_usd"]
                    for r in report["by_company"]
                    if r["control"] == "indirect"
                } == {
                    "Meridian Components": 50000000,
                    "Meridian Freight Services": 27000000,
                }
                decision = json.loads(
                    (tmp_path / (report["analysis_ref"] + ".json")).read_text()
                )
                assert (
                    len(decision["paths"]) == 5
                    and len(decision["active_policies"]) == 1
                )
                assert len(decision["identities"]) > 0
                projection = bank.project(report, 50000000, 350000000)
                assert projection["projected_usage_usd"] == 372000000
                assert projection["projected_excess_usd"] == 22000000
        finally:
            proc.stdin.close()
