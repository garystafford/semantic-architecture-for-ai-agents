"""One FastAPI process, stateless MCP transport and a shared authorization boundary."""

import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from mcp.server.fastmcp import Context, FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from pydantic import StrictInt
from starlette.concurrency import run_in_threadpool

from .operations import Denied, Operations, Runtime
from .portfolio import SEGMENT
from .source import DAY


def create_app(runtime=None):
    os.umask(0o077)
    rt = runtime or Runtime()
    ops = Operations(rt)
    mcp = FastMCP(
        "Harbor Credit",
        stateless_http=True,
        json_response=True,
        streamable_http_path="/",
        transport_security=TransportSecuritySettings(
            enable_dns_rebinding_protection=True,
            allowed_hosts=["localhost:*", "127.0.0.1:*", "testserver"],
            allowed_origins=["http://localhost:*", "http://127.0.0.1:*"],
        ),
    )

    def invoke(headers, op, args, transport="REST"):
        try:
            return ops.call(headers, op, args, transport=transport)
        except Denied:
            raise HTTPException(403, "Access denied") from None
        except ValueError:
            raise HTTPException(
                422, "Invalid request or conflicting source evidence"
            ) from None
        except Exception:  # noqa: BLE001 - keep private driver diagnostics off the wire
            raise HTTPException(503, "Release or source unavailable") from None

    def tool(ctx, op, **params):
        try:
            return invoke(ctx.request_context.request.headers, op, params, "MCP")
        except HTTPException as exc:
            return {"error": exc.detail, "status_code": exc.status_code}

    @mcp.tool(structured_output=False)
    def find_entities(query: str, ctx: Context):
        """Find an authorized parent. Aggregate access uses 'authorized group'."""
        return tool(ctx, "find_entities", query=query)

    @mcp.tool(structured_output=False)
    def analyze_exposure(
        group_id: str, ctx: Context, collateral_haircut_pct: StrictInt = 0
    ):
        """Calculate group exposure for a selection returned in this interaction."""
        return tool(
            ctx,
            "analyze_exposure",
            group_id=group_id,
            collateral_haircut_pct=collateral_haircut_pct,
        )

    @mcp.tool(structured_output=False)
    def project_credit(
        analysis_ref: str,
        additional_usd: StrictInt,
        ctx: Context,
        proposed_limit_usd: StrictInt | None = None,
    ):
        """Project from an authorized completed analysis in this interaction."""
        return tool(
            ctx,
            "project_credit",
            analysis_ref=analysis_ref,
            additional_usd=additional_usd,
            proposed_limit_usd=proposed_limit_usd,
        )

    @mcp.tool(structured_output=False)
    def analyze_portfolio(ctx: Context, as_of: str = DAY, segment: str = SEGMENT):
        """Consolidate the authorized corporate book at close. Portfolio grant required."""
        return tool(ctx, "analyze_portfolio", as_of=as_of, segment=segment)

    @asynccontextmanager
    async def lifespan(app):
        async with mcp.session_manager.run():
            yield
        rt.graph.client.close()
        if getattr(rt, "portfolio", None):
            rt.portfolio.graph.client.close()

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.ops = ops

    @app.middleware("http")
    async def boundary(request, call_next):
        if request.url.path.rstrip("/") == "/mcp":
            try:
                ops.authorize_mcp(request.headers)
            except Denied:
                return JSONResponse({"detail": "Access denied"}, status_code=403)
            except Exception:  # noqa: BLE001 - keep private driver diagnostics off the wire
                return JSONResponse({"detail": "Unavailable"}, status_code=503)
            request.scope["path"] = "/mcp/"
        result = await call_next(request)
        result.headers["cache-control"] = "no-store"
        return result

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.get("/ready")
    def ready():
        try:
            rt.current()
            rt.graph.ready()
            if getattr(rt, "portfolio", None):
                rt.portfolio.ready()
        except Exception:  # noqa: BLE001 - keep private driver diagnostics off the wire
            raise HTTPException(503, "Unavailable") from None
        return {"status": "ready"}

    @app.get("/v1/ontology/version")
    def version(request: Request):
        return invoke(request.headers, "access", {})

    @app.get("/v1/entities")
    def find(request: Request):
        return invoke(request.headers, "find_entities", dict(request.query_params))

    async def post(request, op):
        try:
            args = await request.json()
            if not isinstance(args, dict):
                raise TypeError
        except (TypeError, ValueError):
            raise HTTPException(422, "Invalid request") from None
        return await run_in_threadpool(invoke, request.headers, op, args)

    @app.post("/v1/exposure/analyze")
    async def analyze(request: Request):
        return await post(request, "analyze_exposure")

    @app.post("/v1/portfolio/analyze")
    async def portfolio(request: Request):
        return await post(request, "analyze_portfolio")

    @app.post("/v1/credit/project")
    async def project(request: Request):
        return await post(request, "project_credit")

    @app.get("/v1/confirmation/{ref}")
    def confirm(ref: str, request: Request):
        return invoke(request.headers, "confirm", {"ref": ref})

    @app.get("/v1/review/{ref}")
    def review(ref: str, request: Request):
        return invoke(request.headers, "review", {"ref": ref})

    app.mount("/mcp", mcp.streamable_http_app())
    return app
