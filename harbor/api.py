"""REST and stateless streamable MCP over the same authorized service."""

import asyncio
import os
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from mcp.server.fastmcp import Context, FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from pydantic import WithJsonSchema
from starlette.concurrency import run_in_threadpool

from . import telemetry
from .contract import MONTHS
from .planner import OperandError, Plan
from .service import Denied, Service

HELP = {
    "discover": "Discover allowed releases, dates and sources. Supply source to list fields, their non-null types and relations.",
    "find": "Search the authorized directory by name, alias, registration or local key. name is the release, q the search text, kind is a source or empty, as_of the close.",
    "query": "Submit a typed analytical plan. Return the ticket. Use wait before requesting a page. Expressions use $field and [op, ...operands]. A relation uses [any,relation,var,predicate] with $var.field. Amounts ending _usd use whole dollars.",
    "status": "Read progress or recover an unconfirmed receipt.",
    "wait": "Wait for one ticket to complete, fail, or be cancelled in the same interaction.",
    "page": "Read a completed ticket with optional cursor. Distinguish full result from displayed page.",
    "cancel": "Cancel a queued or running job.",
    "explain": "Show authorized evidence and calculation for a displayed zero-based index.",
    "total": "Sum an additive field of a ticket over scope all or page. Supply the displayed cursor for a later page.",
    "scenario": "Project a percentage reduction in undrawn exposure for a displayed row without booking it.",
    "assess": "Calculate the same projection and check independently approved scope, cap and breach.",
}


def create_app(service=None):
    os.umask(0o077)
    svc = service or Service()
    server = FastMCP(
        "Harbor Credit",
        stateless_http=True,
        json_response=True,
        streamable_http_path="/",
        transport_security=TransportSecuritySettings(
            enable_dns_rebinding_protection=True,
            allowed_hosts=["127.0.0.1:*", "localhost:*", "semantic:8000", "testserver"],
            allowed_origins=["http://127.0.0.1:*", "http://localhost:*"],
        ),
    )

    def invoke(headers, op, args, channel):
        with telemetry.incoming(headers, op, channel):
            out, code = dispatch(headers, op, args, channel)
            telemetry.result(out)
            return out, code

    def dispatch(headers, op, args, channel, *, subscribe=False):
        try:
            if subscribe:
                if not isinstance(args, dict) or not isinstance(
                    args.get("ticket"), str
                ):
                    raise ValueError("ticket required")
                return svc.completion(headers, args["ticket"]), 200
            return svc.call(headers, op, args, channel), 200
        except Denied:
            return {"error": "Access denied"}, 403
        except OperandError as exc:
            return {"error": str(exc), "code": "invalid_operand"}, 422
        except (ValueError, KeyError, TypeError, IndexError, AttributeError) as exc:
            return {
                "error": (
                    str(exc)[:128]
                    if type(exc) == ValueError
                    else "Invalid request. Check discovery and plan bindings."
                )
            }, 422
        except Exception:  # noqa: BLE001 - sanitize provider and database failures at the trust boundary
            return {"error": "Unavailable"}, 503

    async def wait_for_job(headers, args, channel):
        # One logical wait covers both authorization checks and suspension.
        with telemetry.incoming(headers, "wait", channel):
            out, code = await wait_until_terminal(headers, args, channel)
            telemetry.result(out)
            return out, code

    async def wait_until_terminal(headers, args, channel):
        signal, code = await run_in_threadpool(
            dispatch, headers, "wait", args, channel, subscribe=True
        )
        if code != 200:
            return signal, code
        if signal is not None:
            # Never hold a SQLite transaction or a request thread while waiting.
            # Disconnecting one client must not cancel other readers' waits.
            await asyncio.shield(asyncio.wrap_future(signal))
        # Check access, expiry and release again before returning a terminal state.
        return await run_in_threadpool(dispatch, headers, "wait", args, channel)

    def mcp_tool(ctx, op, **args):
        return invoke(ctx.request_context.request.headers, op, args, "MCP")[0]

    @server.tool(description=HELP["discover"])
    async def discover(ctx: Context, source: str = "", as_of: str = ""):
        # Reading dated definitions can wait on Fuseki. Keep status and cancel
        # available while a browser restores a report and refreshes its guide.
        return await run_in_threadpool(
            mcp_tool, ctx, "discover", source=source, as_of=as_of
        )

    @server.tool(description=HELP["find"])
    def find(
        ctx: Context,
        name: str,
        q: str,
        as_of: str,
        kind: str = "",
        offset: int = 0,
        limit: int = 25,
        cutoff: str = "",
        reporting: str = "reconstructed",
    ):
        return mcp_tool(
            ctx,
            "find",
            name=name,
            q=q,
            as_of=as_of,
            kind=kind,
            offset=offset,
            limit=limit,
            **(
                {"cutoff": cutoff, "reporting": reporting}
                if os.getenv("HARBOR_OPERATIONAL") == "1"
                else {}
            ),
        )

    @server.tool(description=HELP["query"])
    def query(
        ctx: Context,
        plan: Annotated[dict, WithJsonSchema(Plan.model_json_schema())],
        idempotency_key: str,
    ):
        # Advertise the typed schema but defer expression diagnostics until the
        # shared service knows the caller's role, just as for REST.
        return mcp_tool(ctx, "query", plan=plan, idempotency_key=idempotency_key)

    @server.tool(description=HELP["wait"])
    async def wait(ctx: Context, ticket: str):
        headers = ctx.request_context.request.headers
        out, _ = await wait_for_job(headers, {"ticket": ticket}, "MCP")
        return out

    @server.tool(description=HELP["status"])
    def status(
        ctx: Context,
        ticket: str = "",
        receipt_key: str = "",
        release_id: str = "",
        plan_hash: str = "",
    ):
        if receipt_key or release_id or plan_hash:
            return mcp_tool(
                ctx,
                "status",
                ticket=ticket,
                receipt_key=receipt_key,
                release_id=release_id,
                plan_hash=plan_hash,
            )
        return mcp_tool(ctx, "status", ticket=ticket)

    @server.tool(description=HELP["cancel"])
    def cancel(ctx: Context, ticket: str):
        return mcp_tool(ctx, "cancel", ticket=ticket)

    if os.getenv("HARBOR_OPERATIONAL") == "1":

        @server.tool(
            description="Retrieve a previously approved report and its evidence."
        )
        def issued(ctx: Context, document: str):
            return mcp_tool(ctx, "issued", document=document)

        @server.tool(description="List authorized issued reports.")
        def documents(ctx: Context):
            return mcp_tool(ctx, "documents")

    @server.tool(description=HELP["page"])
    def page(ctx: Context, ticket: str, cursor: str = ""):
        return mcp_tool(ctx, "page", ticket=ticket, cursor=cursor)

    @server.tool(description=HELP["explain"])
    def explain(
        ctx: Context,
        ticket: str,
        cursor: str = "",
        index: int = 0,
        evidence_offset: int = 0,
    ):
        return mcp_tool(
            ctx,
            "explain",
            ticket=ticket,
            cursor=cursor,
            index=index,
            evidence_offset=evidence_offset,
        )

    @server.tool(description=HELP["total"])
    def total(ctx: Context, ticket: str, scope: str, field: str, cursor: str = ""):
        return mcp_tool(
            ctx, "total", ticket=ticket, scope=scope, field=field, cursor=cursor
        )

    @server.tool(description=HELP["scenario"])
    def scenario(
        ctx: Context,
        ticket: str,
        reduce_undrawn_pct: int,
        index: int = 0,
        cursor: str = "",
    ):
        return mcp_tool(
            ctx,
            "scenario",
            ticket=ticket,
            reduce_undrawn_pct=reduce_undrawn_pct,
            index=index,
            cursor=cursor,
        )

    @server.tool(description=HELP["assess"])
    def assess(
        ctx: Context,
        ticket: str,
        reduce_undrawn_pct: int = 0,
        index: int = 0,
        cursor: str = "",
    ):
        return mcp_tool(
            ctx,
            "assess",
            ticket=ticket,
            reduce_undrawn_pct=reduce_undrawn_pct,
            index=index,
            cursor=cursor,
        )

    @asynccontextmanager
    async def lifespan(app):
        telemetry.configure("semantic")
        try:
            async with server.session_manager.run():
                yield
            svc.shutdown.set()
            svc.pool.shutdown(cancel_futures=True)
            svc.rt.http.close()
        finally:
            telemetry.shutdown()

    app = FastAPI(
        title="Harbor Credit 2.0",
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )

    @app.middleware("http")
    async def boundary(request, call_next):
        if request.url.path.rstrip("/") == "/mcp":
            try:
                svc.authorize(request.headers)
            except Denied:
                return JSONResponse({"error": "Access denied"}, status_code=403)
            request.scope["path"] = "/mcp/"
        response = await call_next(request)
        response.headers["cache-control"] = "no-store"
        return response

    @app.get("/ready")
    def ready():
        try:
            svc.rt.graph([]).reference(MONTHS[-1])
            return {"ready": True, "manifest": svc.rt.version}
        except Exception:  # noqa: BLE001 - sanitize provider and database failures at the trust boundary
            return JSONResponse({"ready": False}, status_code=503)

    @app.post("/v2/{operation}")
    async def post(operation: str, request: Request):
        if operation not in HELP and not (
            os.getenv("HARBOR_OPERATIONAL") == "1"
            and operation in ("issue", "issued", "documents", "operations")
        ):
            return JSONResponse({"error": "unrecognized operation"}, status_code=404)
        try:
            params = await request.json()
        except ValueError:
            return JSONResponse({"error": "invalid JSON"}, status_code=422)
        if operation == "wait":
            out, code = await wait_for_job(request.headers, params, "REST")
        else:
            out, code = await run_in_threadpool(
                invoke, request.headers, operation, params, "REST"
            )
        return JSONResponse(out, status_code=code)

    app.mount("/mcp", server.streamable_http_app())
    return app
