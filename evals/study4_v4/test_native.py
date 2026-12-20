"""Opt-in local native qualification. No model client, reference reports or held-out prompts."""

import os

import pytest

from .contract import PREFIX, ROLES, SOURCES, SYSTEMS, Invalid, dump
from .queries import compile_read
from .sources import Native, mongo_enforced, verify_bank
from .tools import Session

pytestmark = pytest.mark.skipif(
    os.getenv("ESI_TEST_NATIVE") != "1",
    reason="requires the authenticated synthetic bank",
)


@pytest.fixture
def native():
    with Native() as db:
        yield db


def test_anonymous_denial():
    from pymongo import MongoClient
    from pymongo.errors import OperationFailure

    mongo_enforced()
    with (
        MongoClient(
            "127.0.0.1", 27018, serverSelectionTimeoutMS=5000, retryReads=False
        ) as c,
        pytest.raises(OperationFailure) as err,
    ):
        c.kyc.e3_bank_parties.find_one({"_id": {"$in": []}})
    assert err.value.code == 13


@pytest.mark.parametrize("s", sorted(SOURCES))
def test_native_grants_and_denials(native, s):
    # Never target any actual row, even if access control was misconfigured.
    c = native.clients[s]
    if s == "kyc":
        from pymongo.errors import OperationFailure

        with pytest.raises(OperationFailure) as err:
            c.kyc.e3_pilot_parties.find_one({"_id": {"$in": []}})
        assert err.value.code == 13
        with pytest.raises(OperationFailure) as err:
            c.kyc.e3_bank_parties.update_one(
                {"_id": {"$in": []}}, {"$set": {"industry": "unused"}}, upsert=False
            )
        assert err.value.code == 13
    elif s in ("core", "risk"):
        import psycopg

        t, f = ("accounts", "account") if s == "core" else ("ratings", "grade")
        assert c.execute("SHOW statement_timeout").fetchone()[0] == "30s"
        assert c.execute("SELECT current_user").fetchone()[0] == "study4_" + s
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute(f"SELECT * FROM e3_pilot_{t} WHERE false")
        with pytest.raises(
            (
                psycopg.errors.ReadOnlySqlTransaction,
                psycopg.errors.InsufficientPrivilege,
            )
        ):
            c.execute(f"UPDATE e3_bank_{t} SET {f}={f} WHERE false")
    elif s == "lending":
        import pymysql

        with c.cursor() as cur:
            cur.execute("SELECT @@session.max_execution_time")
            assert cur.fetchone()[0] == 30000
            for sql, codes in [
                ("SELECT * FROM e3_pilot_lines WHERE false", {1142}),
                ("UPDATE e3_bank_lines SET product=product WHERE false", {1142, 1792}),
            ]:
                with pytest.raises(pymysql.MySQLError) as err:
                    cur.execute(sql)
                assert err.value.args[0] in codes
    else:
        from clickhouse_connect.driver.exceptions import DatabaseError

        assert c.command("SELECT currentUser()") == "study4_trading"
        with pytest.raises(DatabaseError, match=r"code: 497\b"):
            c.query("SELECT * FROM e3_pilot_marks WHERE 0")
        with pytest.raises(DatabaseError, match=r"code: (?:164|497)\b"):
            c.command("INSERT INTO e3_bank_fx SELECT * FROM e3_bank_fx WHERE 0")


@pytest.mark.parametrize("s", ["core", "risk", "lending", "trading"])
def test_invalid_field_then_correction(native, s):
    t = PREFIX + SYSTEMS[s][0]

    def execute(field):
        return list(
            native.read(
                compile_read(
                    ROLES["analyst"],
                    {"source": s, "sql": f"SELECT {field} FROM {t} LIMIT 1"},
                )
            )
        )

    with pytest.raises(Invalid):
        execute("missing_column_offline_only")
    assert len(execute("*")) == 1


def test_dialects_and_paging(native):
    session = Session("A", "analyst", native, lambda *a, **k: None)
    queries = [
        {
            "source": "kyc",
            "collection": "e3_bank_ownership",
            "pipeline": [{"$group": {"_id": "$right", "n": {"$sum": 1}}}],
        },
        {
            "source": "core",
            "sql": "SELECT a.account, SUM(p.delta_minor) AS total FROM e3_bank_accounts a JOIN e3_bank_postings p ON a.account=p.account GROUP BY a.account ORDER BY a.account LIMIT 3",
        },
        {
            "source": "lending",
            "sql": "SELECT l.product, COUNT(*) AS n FROM e3_bank_lines l JOIN e3_bank_pledges p ON p.pledge_id=l.pledge_id GROUP BY l.product",
        },
        {
            "source": "trading",
            "sql": "SELECT ccy, SUM(exposure_minor) AS amount FROM e3_bank_marks GROUP BY ccy",
        },
        {
            "source": "risk",
            "sql": "WITH RECURSIVE r AS (SELECT 1 AS n UNION ALL SELECT n+1 FROM r WHERE n<3) SELECT r.n, COUNT(*) AS count FROM r CROSS JOIN e3_bank_ceilings GROUP BY r.n",
        },
    ]
    results = session.call("read", {"requests": dump(queries)})
    assert len(results) == 5 and all(r.get("rows") for r in results)
    assert (
        sum(r["n"] for r in results[0]["rows"]) == verify_bank()["counts"]["ownership"]
    )
    assert len(results[-1]["rows"]) == 3
    for s, t, field in [
        ("kyc", "parties", "_id"),
        ("core", "accounts", "account"),
        ("risk", "ratings", "review_id"),
        ("lending", "lines", "line_id"),
        ("trading", "counterparties", "cp_id"),
    ]:
        q = {"source": s}
        if s == "kyc":
            q.update(collection=PREFIX + t, filter={}, limit=201, sort=[[field, 1]])
        else:
            q["sql"] = f"SELECT * FROM {PREFIX + t} ORDER BY {field} LIMIT 201"
        first = session.read(q)
        second = session.call("next_page", {"token": first["continuation"]})
        last = session.call("next_page", {"token": second["continuation"]})
        assert [len(x["rows"]) for x in (first, second, last)] == [100, 100, 1]
        assert "continuation" not in last
        assert len(set(first["refs"] + second["refs"] + last["refs"])) == 201


def test_role_boundaries(native):
    s = Session("B", "no_risk", native, lambda *a, **k: None)
    q = {"source": "risk", "sql": "SELECT * FROM e3_bank_ceilings LIMIT 1"}
    assert s.call("read", {"requests": dump([q])}) == [{"error": "denied"}]
    q = {
        "source": "kyc",
        "collection": "e3_bank_parties",
        "filter": {"is_parent": True},
        "limit": 1,
    }
    party = s.read(q)["rows"][0]["_id"]
    matches = s.call("identity", {"ids": [party]})["matches"]
    assert matches and all(m["directory"] != "subjects" for m in matches)
    assert s.call("identity", {"ids": ["not-retrieved"]}) == {"error": "denied"}
    assert s.call("measure", {}) == {"error": "denied"}


@pytest.mark.parametrize("arm", list("ABE"))
def test_public_demo_records(native, arm):
    """Human-written connector test on the public demo group, never an agent answer."""
    from .audit import check_proofs
    from .contract import DAY

    events = []
    s = Session(arm, "analyst", native, lambda tag, **data: events.append((tag, data)))

    def kyc(t, filters):
        return s.read(
            {"source": "kyc", "collection": "e3_bank_" + t, "filter": filters}
        )["rows"]

    def select(source, t, where):
        return s.read(
            {"source": source, "sql": f"SELECT * FROM e3_bank_{t} WHERE {where}"}
        )["rows"]

    def literals(ids):
        import re

        assert ids and all(re.fullmatch(r"[A-Za-z0-9_-]+", i) for i in ids)
        return "(" + ",".join("'" + v + "'" for v in sorted(ids)) + ")"

    (root,) = kyc(
        "parties", {"legal_name": "Meridian Global Holdings", "jurisdiction": "GB"}
    )
    ids = {root["_id"]}
    frontier = ids.copy()
    while frontier:
        edges = kyc("ownership", {"holder": {"$in": sorted(frontier)}})
        frontier = {
            r["investee"]
            for r in edges
            if r["right"] == "control"
            and r["valid_from"] <= DAY <= (r["valid_until"] or "9999-12-31")
        } - ids
        ids.update(frontier)
    assert len(ids) == 5 and len(kyc("parties", {"_id": {"$in": sorted(ids)}})) == 5
    matches = s.dispatch("identity", {"ids": sorted(ids)})["matches"]
    assert matches

    def local(t):
        return literals(
            {
                r["local_id"]
                for r in matches
                if r["status"] == "matched" and r["directory"] == t
            }
        )

    lines = select("lending", "lines", "borrower_id IN " + local("borrowers"))
    accounts = select(
        "core",
        "accounts",
        "loan_ref IN " + literals({r["servicing_ref"] for r in lines}),
    )
    select("lending", "sureties", "obligor IN " + local("borrowers"))
    select(
        "trading", "marks", f"mark_date='{DAY}' AND cp_id IN " + local("counterparties")
    )
    select("trading", "fx", f"rate_date='{DAY}'")
    select("risk", "ceilings", "subject_id IN " + local("subjects"))
    assert len(lines) == 8 and len(accounts) == 12
    assert {d["source"] for tag, d in events if tag == "page" and d["rows"]} == SOURCES
    if arm == "A":
        assert s.kb is None and not any(tag == "reason" for tag, d in events)
    else:
        facts = s.dispatch("ontology", {})
        proofs = {p["id"]: p for p in facts["inferences"]}
        check_proofs(proofs, s.records, s.role)
        assert (
            len(
                [
                    p
                    for k, p in proofs.items()
                    if k.startswith("controls:" + root["_id"] + ":")
                    and len(p["rows"]) > 1
                ]
            )
            == 2
        )
    if arm == "E":
        result = s.dispatch("measure", {"name": "excess", "refs": sorted(s.records)})
        assert not result["gaps"]
        assert result["values"]["gross_usd"] == 322000000
        assert result["values"]["excess_usd"] == 72000000
