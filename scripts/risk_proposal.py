"""Separate Risk submission and approval using distinct PostgreSQL logins."""

import json
import os
import sys
from pathlib import Path

import psycopg

from esi.storage import relational
from harbor.contract import canonical, require
from harbor.native import check_name, root
from scripts.load_sources import private


def isolated():
    require(
        os.getenv("HARBOR_OPERATIONAL") == "1"
        and os.getenv("COMPOSE_PROJECT_NAME") == "harbor7-data",
        "select the isolated bank",
    )


def install(name):
    isolated()
    name = check_name(name)
    table = f"e3_{name}_journal"
    author = f"s_{name}_risk"
    secret = private(root() / "operator" / (author + ".secret"))
    with relational("risk") as con:
        if not con.execute(
            "select 1 from pg_roles where rolname=%s", (author,)
        ).fetchone():
            con.execute(f"CREATE ROLE {author} LOGIN PASSWORD '{secret}'")
        con.execute(f"""CREATE TABLE IF NOT EXISTS {table}_requests
            (event text primary key, author text not null, instruction jsonb not null,
            received timestamptz default now())""")
        con.execute(
            f"GRANT INSERT(event,author,instruction), SELECT ON {table}_requests TO {author}"
        )
        con.execute(f"GRANT SELECT ON {table}_requests TO w_{name}_risk")
        con.execute(
            f"""CREATE OR REPLACE FUNCTION public.{table}_guard() RETURNS trigger
          LANGUAGE plpgsql SET search_path = pg_catalog, public AS $$
          DECLARE approval jsonb := NEW.payload::jsonb -> 'instruction';
          BEGIN
            IF NOT EXISTS (
               SELECT 1 FROM public.{table}_requests WHERE event = approval->>'event'
                 AND author <> approval->>'actor' AND instruction = approval - 'actor'
            ) THEN RAISE EXCEPTION 'Independent risk proposal required'; END IF;
            RETURN NEW;
          END $$"""
        )
        con.execute(
            f"""CREATE OR REPLACE TRIGGER require_proposal BEFORE INSERT ON {table}
            FOR EACH ROW EXECUTE FUNCTION public.{table}_guard()"""
        )


def submitter(name):
    isolated()
    login = "s_" + check_name(name) + "_risk"
    writers = Path(os.getenv("HARBOR_WRITER_DIR", root() / "operator"))
    return psycopg.connect(
        host="risk" if os.getenv("HARBOR_SOURCE_DOCKER") == "1" else "127.0.0.1",
        port=int(os.getenv("ESI_RISK_PORT", "5432")),
        dbname="risk",
        user=login,
        password=(writers / (login + ".secret")).read_text().strip(),
    )


def submit(name, request):
    require(
        request["source"] == "risk" and request["actor"].strip(),
        "risk submitter required",
    )
    terms = {k: v for k, v in request.items() if k != "actor"}
    author = request["actor"]
    with submitter(name) as db:
        table = f"e3_{name}_journal_requests"
        db.execute(
            f"INSERT INTO {table}(event,author,instruction) VALUES(%s,%s,%s::jsonb) ON CONFLICT DO NOTHING",
            (request["event"], author, canonical(terms)),
        )
        require(
            db.execute(
                f"SELECT author,instruction FROM {table} WHERE event=%s",
                (request["event"],),
            ).fetchone()
            == (author, terms),
            "conflicting proposal",
        )


def confirm(db, request):
    submitted = (
        db.sql["risk"]
        .execute(
            f"select author,instruction from {db.prefix}journal_requests where event=%s",
            (request["event"],),
        )
        .fetchone()
    )
    require(
        submitted
        and submitted[0] != request["actor"]
        and submitted[1] == {k: v for k, v in request.items() if k != "actor"},
        "independent matching Risk proposal required",
    )


if __name__ == "__main__":
    os.umask(0o077)
    request = (
        json.load(sys.stdin)
        if sys.argv[2] == "-"
        else json.loads(Path(sys.argv[2]).read_text())
    )
    submit(sys.argv[1], request)
