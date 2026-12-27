"""Closed read-only registry shared by the application and the stdio worker."""

import os
from dataclasses import dataclass
from hashlib import sha256
from types import SimpleNamespace
from typing import Literal

from pydantic import Field
from sqlalchemy import select

from src.core.exceptions import ResourceNotFoundError
from src.database.engine import transaction
from src.database.models import SupportTicket, now
from src.knowledge.service import (
    Citation,
    Closed,
    Query,
    RetrievalError,
    authorized,
    provider,
    retrieve,
    topics,
)
from src.services import security
from src.services.approval_policy import Actor, Forbidden
from src.services.commerce import cancellation_eligible
from src.tools import _FAQ
from src.workflows import specialists
from src.workflows.types import Task

SERVER = "resolveai-reads"
NAMES = dict(
    status="get_order_status",
    details="get_order_details",
    history="get_order_history",
    track="get_shipping_status",
    cancel="check_cancellation_eligibility",
    investigate="inspect_delivery",
    payment="get_payment_status",
    transactions="get_payment_history",
    eligibility="check_refund_eligibility",
    refund_status="get_refund_status",
    reconcile="inspect_payment_discrepancy",
    replacement="check_replacement",
    **{"return": "check_return"},
    policy="search_policy",
)


class Empty(Closed):
    pass


class OrderArg(Closed):
    order_id: int = Field(ge=1, le=2147483647)


class TicketArg(Closed):
    ticket_id: int = Field(ge=1)


class PolicyArg(Closed):
    topic: str = Field(min_length=1, max_length=600)


class EvidenceArg(Closed):
    source: str = Field(pattern=r"^[a-z]+-t[0-9]+-v[0-9]+\.md$")


class Telemetry(Closed):
    provider: Literal["synthetic", "local_faq", "trustrag", "fixture"] | None = None
    retrieval_ms: float | None = None
    passages: int = 0
    citations: list[Citation] = []
    validation: str | None = None
    retries: int = 0
    correlation: str | None = None


class Payload(Closed):
    order_id: int | None = None
    payment_id: int | None = None
    status: str | None = None
    items: list[str] | None = None
    amount: str | None = None
    currency: str | None = None
    date: str | None = None
    payment: str | None = None
    refunded: str | None = None
    available: str | None = None
    eligible: bool | None = None
    cancellable: bool | None = None
    reason: str | None = None
    claims: list[list[int | str]] | None = None
    reviews: list[str] | None = None
    policy: str | None = None
    text: str | None = None
    orders: list[list[int | str]] | None = None
    tickets: list[list[int | str]] | None = None
    ticket_id: int | None = None
    metadata: Citation | None = None
    healthy: bool | None = None


class Reply(Closed):
    tool: str
    status: Literal["ok", "insufficient", "denied", "failed"]
    data: Payload
    evidence: list[str]
    metadata: Telemetry = Telemetry()
    error: (
        Literal[
            "unauthorized",
            "unavailable",
            "invalid_response",
            "timeout",
            "insufficient",
            "missing",
            "unsupported",
            "conflict",
            "ambiguous",
            "storage",
        ]
        | None
    ) = None


@dataclass(frozen=True)
class Spec:
    args: type[Closed]
    permission: str
    description: str
    sensitivity: str
    operation: str | None = None
    server: str = SERVER
    roles: tuple = ("customer",)
    read_only: bool = True
    approval: bool = False
    retries: int = 0
    timeout: int = 15
    output: type[Closed] = Reply


REGISTRY = {
    name: Spec(
        Empty if op == "history" else PolicyArg if op == "policy" else OrderArg,
        security.TOOLS[op],
        name.replace("_", " ").capitalize(),
        "public-policy" if op == "policy" else "owner",
        op,
    )
    for op, name in NAMES.items()
}
REGISTRY.update(
    {
        "retrieve_policy_evidence": Spec(
            EvidenceArg, "chat", "Retrieve approved policy text", "public-policy"
        ),
        "get_authorized_source_metadata": Spec(
            EvidenceArg, "chat", "Read approved policy metadata", "public-policy"
        ),
        "check_knowledge_health": Spec(
            Empty, "chat", "Check configured knowledge provider", "service"
        ),
        "get_ticket_status": Spec(TicketArg, "tickets.read", "Read owned ticket status", "owner"),
        "get_authorized_ticket_history": Spec(
            Empty, "tickets.read", "List the latest owned tickets", "owner"
        ),
        "prepare_escalation": Spec(
            OrderArg, "chat", "Prepare an advisory case summary without saving it", "owner"
        ),
    }
)


class ServiceError(Exception):
    def __init__(self, category):
        self.category = category
        super().__init__(category)


def validate(name, args):
    if name not in REGISTRY:
        raise ServiceError("unknown_tool")
    try:
        return REGISTRY[name].args.model_validate(args)
    except ValueError:
        raise ServiceError("invalid_arguments") from None


def verify_citations(name, args, reply, actor):
    meta = reply.metadata
    if not meta.citations or meta.validation != "ok" or meta.passages < len(meta.citations):
        raise ValueError()
    scope = authorized(actor, meta.provider == "trustrag")
    expected, statements = [], []
    if name == "search_policy":
        expected = topics(QUERIES.get(args["topic"], args["topic"]))
    elif name == "check_return":
        expected = ["return"]
    else:
        expected = [scope[args["source"]].topic]
        if reply.data.metadata != meta.citations[0]:
            raise ValueError()
    actual = []
    for c in meta.citations:
        if meta.provider == "local_faq":
            topic = c.source.removeprefix("faq.v1.")
            if c != Citation(
                id=f"faq.v1.{topic}", source=f"faq.v1.{topic}", title="Store FAQ", version=1
            ) or not any(d.topic == topic and not d.tenant for d in scope.values()):
                raise ValueError()
            statements.append(_FAQ[topic])
        else:
            d = scope[c.source]
            if (c.id, c.title, c.section, c.version) != (d.id, d.title, d.section, d.version):
                raise ValueError()
            topic = d.topic
            statements.append(f"{d.text} [{c.title}, {c.section} | {c.id}]")
        actual.append(topic)
    if sorted(actual) != sorted(expected):
        raise ValueError()
    if name != "get_authorized_source_metadata":
        value = reply.data.policy if name == "check_return" else reply.data.text
        if value != " ".join(statements):
            raise ValueError()


def verify_reply(name, args, raw, actor=None):
    try:
        reply = Reply.model_validate(raw)
        if reply.tool != name:
            raise ValueError()
        if reply.status == "ok":
            if not reply.evidence or reply.error:
                raise ValueError()
            data = reply.data.model_dump(exclude_none=True)
            op = REGISTRY[name].operation
            for key in ("order_id", "ticket_id"):
                if key in args and data.get(key) != args[key]:
                    raise ValueError()
            required = {
                "history": ["orders"],
                "details": ["status", "amount", "currency", "date", "items"],
                "cancel": ["status", "payment", "cancellable"],
                "payment": ["payment", "currency", "amount"],
                "reconcile": ["payment"],
                "eligibility": ["eligible"],
                "return": ["eligible", "policy"],
                "refund_status": ["claims", "reviews", "currency"],
                "transactions": ["claims", "reviews", "currency"],
                "policy": ["text"],
                "get_ticket_status": ["status"],
                "get_authorized_ticket_history": ["tickets"],
                "get_authorized_source_metadata": ["metadata"],
                "retrieve_policy_evidence": ["text"],
                "check_knowledge_health": ["healthy"],
                "prepare_escalation": ["text"],
            }
            if not set(required.get(op or name, ["status"])).issubset(data):
                raise ValueError()
            if op == "cancel" and data["cancellable"] != cancellation_eligible(
                data["status"], data["payment"]
            ):
                raise ValueError()
            if data.get("eligible") and "available" not in data:
                raise ValueError()
            if any(c.id not in reply.evidence for c in reply.metadata.citations):
                raise ValueError()
            if op in {"return", "policy"} or REGISTRY[name].sensitivity == "public-policy":
                if not actor:
                    raise ValueError()
                verify_citations(name, args, reply, actor)
            elif reply.metadata.citations:
                raise ValueError()
        elif (
            not reply.error
            or reply.metadata.citations
            or (reply.data.model_dump(exclude_none=True) or reply.evidence)
        ):
            raise ValueError()
        return reply
    except (ValueError, TypeError, KeyError):
        raise ServiceError("invalid_response") from None


def authorize(engine, identity, spec):
    if not identity.user_id or not identity.session_id:
        raise Forbidden()
    with transaction(engine) as db:
        actor = security.check_actor(db, Actor.customer(identity), spec.permission)
        if actor.role not in spec.roles:
            raise Forbidden()
    return actor


QUERIES = {
    "contact": "contact support",
    "return": "return policy",
    "refund": "refund timing",
    "cancel": "cancel policy",
    "international": "international shipping",
    "approval": "approval policy",
    "damage": "damaged products",
    "billing": "billing",
    "account": "account",
    "unknown": "unknown policy",
}


def policy_result(engine, actor, backend, topic, correlation):
    request = Query(text=QUERIES.get(topic, topic), correlation=correlation)
    result = retrieve(engine, actor, request, backend)
    meta = Telemetry(
        provider=result.provider,
        retrieval_ms=result.elapsed_ms,
        passages=result.retrieved,
        citations=result.citations,
        validation=result.status,
        retries=result.retries,
        correlation=correlation,
    )
    if result.status != "ok":
        return (
            {},
            [],
            {
                "unauthorized": "denied",
                "invalid_response": "failed",
                "unavailable": "failed",
                "timeout": "failed",
            }.get(result.status, "insufficient"),
            meta,
            result.status,
        )
    refs = [c.id for c in result.citations]
    text = (
        " ".join(p.text for p in result.passages)
        if backend.name == "local_faq"
        else result.answer()
    )
    return {"text": text}, refs, "ok", meta, None


def execute(engine, identity, name, args, correlation, backend=None):
    parsed = validate(name, args)
    spec = REGISTRY[name]
    actor = authorize(engine, identity, spec)
    op = spec.operation
    meta = Telemetry(correlation=correlation)
    status, error = "ok", None
    own = backend is None and (
        op in {"return", "policy"} or spec.sensitivity in {"service", "public-policy"}
    )
    if own:
        try:
            backend = provider()
        except RetrievalError:
            raise ServiceError("unavailable") from None
    try:
        run = SimpleNamespace(engine=engine, principal=identity, owner=identity.model_dump())
        if op == "policy":
            data, refs, status, meta, error = policy_result(
                engine, actor, backend, parsed.topic, correlation
            )
        elif op == "return":
            data, refs, status = specialists.read_task(
                run, Task(tool="eligibility", order_id=parsed.order_id), None
            )
            evidence, cites, status, meta, error = policy_result(
                engine, actor, backend, "return", correlation
            )
            if status == "ok":
                data["policy"] = evidence["text"]
                refs += cites
            else:
                data, refs = {}, []
        elif op:
            data, refs, status = specialists.read_task(run, Task(tool=op, **args), None)
            if op == "cancel":
                data["cancellable"] = cancellation_eligible(data["status"], data["payment"])
        elif name == "check_knowledge_health":
            data, refs = {"healthy": backend.check_health()}, ["provider.health"]
        elif name in {"retrieve_policy_evidence", "get_authorized_source_metadata"}:
            doc = authorized(actor, backend.name == "trustrag").get(parsed.source)
            if not doc or backend.name == "local_faq":
                raise ResourceNotFoundError()
            data, refs, status, meta, error = policy_result(
                engine, actor, backend, doc.topic, correlation
            )
            if status == "ok":
                data["metadata"] = meta.citations[0]
                if name == "get_authorized_source_metadata":
                    data.pop("text")
        elif name == "prepare_escalation":
            info, refs, status = specialists.read_task(
                run, Task(tool="status", order_id=parsed.order_id), None
            )
            data = dict(
                order_id=parsed.order_id,
                text="Review order status " + info["status"] + ". No ticket created.",
            )
        else:
            with transaction(engine) as db:
                stmt = select(SupportTicket).filter_by(**run.owner)
                if name == "get_ticket_status":
                    row = db.scalar(stmt.filter_by(ticket_id=parsed.ticket_id))
                    if not row:
                        raise ResourceNotFoundError()
                    data, refs = (
                        dict(ticket_id=row.ticket_id, status=row.status),
                        [f"ticket.{row.ticket_id}"],
                    )
                else:
                    data = dict(
                        tickets=[
                            [r.ticket_id, r.status]
                            for r in db.scalars(
                                stmt.order_by(SupportTicket.ticket_id.desc()).limit(20)
                            )
                        ]
                    )
                    refs = ["tickets.history"]
        authorize(engine, identity, spec)
        return verify_reply(
            name,
            args,
            dict(tool=name, data=data, evidence=refs, status=status, metadata=meta, error=error),
            actor,
        )
    finally:
        if own:
            backend.close()


def read(run, task, policies):
    transport = os.getenv("RESOLVE_TOOL_TRANSPORT", "direct")
    corr = sha256(run.w.request_id.encode()).hexdigest()[:32]
    if transport == "mcp":
        from src.protocol.client import bridge

        args = (
            {}
            if task.tool == "history"
            else {"topic": task.topic}
            if task.tool == "policy"
            else {"order_id": task.order_id}
        )
        reply, trace = bridge(run.engine).call(
            run.principal,
            NAMES[task.tool],
            args,
            corr,
            timeout=max(0.001, (run.w.deadline - now()).total_seconds()),
        )
    elif transport == "direct":
        trace = {"backend": "direct", "correlation": corr}
        if task.tool not in {"return", "policy"} or not hasattr(policies, "search"):
            data, refs, status = specialists.read_task(run, task, policies)
            if task.tool in {"policy", "return"}:
                trace.update(
                    provider="local_faq"
                    if type(policies) is specialists.LocalPolicy
                    else "fixture",
                    validation=status,
                    passages=int(status == "ok"),
                )
            return data, refs, status, trace
        args = {"topic": task.topic} if task.tool == "policy" else {"order_id": task.order_id}
        reply = execute(run.engine, run.principal, NAMES[task.tool], args, corr, policies)
    else:
        raise ServiceError("unavailable")
    trace.update(reply.metadata.model_dump(exclude_none=True))
    if reply.error:
        trace["failure"] = reply.error
        trace["fallback_reason"] = reply.error
    return reply.data.model_dump(exclude_none=True), reply.evidence, reply.status, trace
