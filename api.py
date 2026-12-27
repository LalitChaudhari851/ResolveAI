"""Local synthetic support API. All identity is server-selected."""

import asyncio
import json
import logging
import os
import time
from contextlib import asynccontextmanager
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import Depends, FastAPI, Header, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Engine
from starlette.concurrency import run_in_threadpool
from starlette.middleware.trustedhost import TrustedHostMiddleware

from src import (
    article_api,
    auth_api,
    browser_api,
    customer_api,
    dashboard_api,
    experience_api,
    local_accounts,
)
from src.approval_api import router
from src.core.config import Identity
from src.core.exceptions import BusinessError, InvalidRequestError
from src.database.engine import check_database, default_engine, transaction
from src.database.repositories import Repository
from src.http_controls import BodyLimit
from src.logging_config import configure_logging, request_context
from src.operations_api import router as ops
from src.orchestrator import run_orchestrator
from src.schemas.refund import RefundRequest
from src.services import security
from src.services.approvals import expire_idle
from src.services.chat import safe_text
from src.workflows.progress import stage
from src.workflows.runtime import recover, request_review, turn
from src.workflows.storage import by_request, conversation, inspect_run

configure_logging()
logger = logging.getLogger("support_agent.api")


async def expiry_loop(stopped, engine_factory):
    while not stopped.is_set():
        try:
            await asyncio.wait_for(stopped.wait(), timeout=30)
        except TimeoutError:
            try:
                await run_in_threadpool(expire_idle, engine_factory())
            except Exception as exc:
                logger.warning("Approval expiry sweep failed (%s)", type(exc).__name__)


@asynccontextmanager
async def lifespan(app):
    stopped = asyncio.Event()
    engine = app.dependency_overrides.get(default_engine, default_engine)
    worker = asyncio.create_task(expiry_loop(stopped, engine))
    try:
        yield
    finally:
        stopped.set()
        await worker
    import sys

    if "src.protocol.client" in sys.modules:
        from src.protocol.client import close_all

        close_all()
    if default_engine.cache_info().currsize:
        default_engine().dispose()


app = FastAPI(
    title="ResolveAI local synthetic support",
    version="5.0.0",
    lifespan=lifespan,
    docs_url=None if os.getenv("RESOLVE_ENV") == "production" else "/docs",
    redoc_url=None,
    openapi_url=None if os.getenv("RESOLVE_ENV") == "production" else "/openapi.json",
)

Database = Annotated[Engine, Depends(default_engine)]
app.include_router(router)


app.include_router(auth_api.router)
app.include_router(auth_api.admin)
app.include_router(ops)
app.include_router(browser_api.router)
app.include_router(dashboard_api.router)
app.include_router(customer_api.router)
app.include_router(local_accounts.router)
app.include_router(article_api.router)
app.include_router(experience_api.router)
app.add_middleware(BodyLimit)
app.add_middleware(
    TrustedHostMiddleware,
    allowed_hosts=["localhost", "127.0.0.1"]
    + (["testserver"] if os.getenv("RESOLVE_ENV") == "test" else []),
)


def customer(actor: auth_api.Principal):
    return security.customer_identity(actor)


Principal = Annotated[Identity, Depends(customer)]


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    reply_to: str | None = Field(None, pattern=r"^[0-9a-f]{32}$")
    request_id: str | None = Field(None, pattern=r"^[a-zA-Z0-9_.:-]{1,128}$")
    message: str = Field(min_length=1, max_length=4000)
    session_id: str | None = Field(None, pattern=r"^[a-zA-Z0-9_-][a-zA-Z0-9_.:-]{0,127}$")


class ToolCall(BaseModel):
    agent: str
    tool: str
    args: dict
    result: dict | str | None = None


class Usage(BaseModel):
    input_tokens: int | None = None
    output_tokens: int | None = None
    total_tokens: int | None = None


class ChatResponse(BaseModel):
    session_id: str
    reply: str
    agent: str
    trace: list[ToolCall]
    usage: Usage
    approval_id: str | None = None
    approval_status: str | None = None
    receipt: dict | None = None
    cached: bool = False
    workflow_id: str
    request_id: str
    status: str
    mode: str
    events: list[dict] = []
    intents: list[str] = []
    model: dict = {}
    counters: dict = {}
    ticket_id: int | None = None
    latency_ms: float = 0
    retries: int = 0
    handoffs: int = 0
    error: str | None = None


class TicketSummary(BaseModel):
    ticket_id: int
    order_id: int | None
    details: dict | None = None
    subject: str
    status: str


def error_response(exc):
    return JSONResponse(
        status_code=exc.status,
        content={"error": {"category": type(exc).__name__, "message": str(exc)}},
    )


@app.exception_handler(BusinessError)
async def business_error(request, exc):
    request.state.category = type(exc).__name__
    actor = getattr(request.state, "actor", None)
    if actor and (exc.status in {403, 404} or request.url.path.endswith("/resume")):
        try:
            with transaction(request.state.engine, write=True) as db:
                security.audit(
                    db,
                    "resume.denied"
                    if request.url.path.endswith("/resume")
                    else "permission.denied",
                    actor.tenant_id,
                    actor.user_id,
                    "route",
                    getattr(request.scope.get("route"), "name", None),
                    reason=type(exc).__name__,
                    outcome="denied",
                )
        except BusinessError:
            logger.warning("denial_audit_unavailable")
    return error_response(exc)


@app.exception_handler(RequestValidationError)
async def validation_error(request, exc):
    return await business_error(request, InvalidRequestError())


@app.middleware("http")
async def log_requests(request: Request, call_next):
    start = time.perf_counter()
    rid = uuid4().hex
    try:
        cid = str(UUID(request.headers.get("X-Correlation-ID", "")))
    except ValueError:
        cid = rid
    token = request_context.set({"request_id": rid, "correlation_id": cid})
    try:
        try:
            response = await call_next(request)
        except Exception:
            request.state.category = "UnexpectedError"
            response = JSONResponse(
                status_code=500,
                content={"error": {"category": "UnexpectedError", "message": "Internal error."}},
            )
        response.headers.update(
            {
                "X-Content-Type-Options": "nosniff",
                "X-Frame-Options": "DENY",
                "Referrer-Policy": "no-referrer",
                "Cache-Control": "no-store",
                "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
                "Content-Security-Policy": "frame-ancestors 'none'; base-uri 'none'; object-src 'none'",
            }
        )
        if response.status_code == 401:
            response.headers["WWW-Authenticate"] = "Bearer"
        response.headers["X-Request-ID"] = rid
        response.headers["X-Correlation-ID"] = cid
        route = request.scope.get("route")
        logger.info(
            "request",
            extra={
                "extra_fields": {
                    "operation": getattr(route, "name", "unknown"),
                    "status": response.status_code,
                    "success": response.status_code < 400,
                    "category": getattr(request.state, "category", None),
                    "duration_ms": round((time.perf_counter() - start) * 1000, 2),
                }
            },
        )
        return response
    finally:
        request_context.reset(token)


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/ready")
def ready(db: Database):
    security.signing()
    check_database(db)
    return {"status": "ready"}


@app.post(
    "/v1/mock/refunds", response_model=ChatResponse, summary="Submit a synthetic refund for review"
)
def mock_refund(
    command: RefundRequest,
    db: Database,
    identity: Principal,
    idempotency_key: Annotated[str, Header(pattern=r"^[A-Za-z0-9_.:-]{1,128}$")],
):
    return request_review(db, identity, command, idempotency_key)


@app.get("/v1/tickets", response_model=list[TicketSummary])
def tickets(
    db: Database, identity: Principal, offset: auth_api.Offset = 0, limit: auth_api.Limit = 50
):
    with transaction(db) as session:
        return [
            TicketSummary.model_validate(row, from_attributes=True)
            for row in Repository(session, identity).tickets(offset, limit)
        ]


@app.post("/chat", response_model=ChatResponse)
def chat(req: ChatRequest, identity: Principal, db: Database):
    if any(
        value and (len(value) > 42 or value.startswith("ra_")) and safe_text(value) != value
        for value in (req.session_id, req.request_id)
    ):
        raise InvalidRequestError()
    return turn(
        db,
        identity,
        req.message,
        req.session_id,
        req.request_id,
        reply_to=req.reply_to,
        invoke=run_orchestrator,
    )


@app.post(
    "/chat/stream",
    response_class=StreamingResponse,
    responses={200: {"content": {"application/x-ndjson": {}}}},
)
async def chat_stream(req: ChatRequest, identity: Principal, db: Database):
    """Stream real workflow stages and verified reply fragments, then the canonical result."""

    async def frames():
        queue = asyncio.Queue()
        loop = asyncio.get_running_loop()

        def execute():
            token = stage.set(lambda label: loop.call_soon_threadsafe(queue.put_nowait, label))
            try:
                result = chat(req, identity, db)
                with transaction(db) as session:
                    security.check_owner(session, identity, "chat")
                return ChatResponse.model_validate(result).model_dump(mode="json")
            finally:
                stage.reset(token)
                loop.call_soon_threadsafe(queue.put_nowait, None)

        def frame(**fields):
            return json.dumps(fields) + "\n"

        yield frame(stage="accepted")
        task = asyncio.create_task(run_in_threadpool(execute))
        try:
            while (label := await queue.get()) is not None:
                yield frame(stage=label)
            result = await task
        except BusinessError as exc:
            yield frame(error=str(exc), status=exc.status)
            return
        except Exception:
            logger.error("Chat streaming failed")
            yield frame(error="Reply unavailable. Retry this request.", status=500)
            return
        finally:
            if not task.done():
                task.cancel()
        reply = result["reply"]
        for i in range(0, len(reply), 32):
            yield frame(delta=reply[i : i + 32])
        yield frame(result=result)

    return StreamingResponse(
        frames(),
        media_type="application/x-ndjson",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )


@app.get("/v1/conversations/{session_id}")
def get_conversation(session_id: str, db: Database, identity: Principal):
    return conversation(db, identity, session_id)


@app.get("/v1/requests/{request_id}")
def lookup_request(request_id: str, db: Database, identity: Principal):
    return by_request(db, identity, request_id)


@app.get("/v1/workflows/{workflow_id}")
def get_workflow(workflow_id: str, db: Database, identity: Principal):
    return inspect_run(db, identity, workflow_id)


@app.post("/v1/workflows/{workflow_id}/resume", response_model=ChatResponse)
def resume_workflow(workflow_id: str, db: Database, identity: Principal):
    return recover(db, identity, workflow_id, public=True)
