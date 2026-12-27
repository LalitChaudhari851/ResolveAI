"""Bounded projections for the browser. Operations remain in the existing services."""

import os
from collections import Counter, defaultdict
from datetime import timedelta
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Query
from sqlalchemy import String, cast, func, or_, select

from src.auth_api import Database, Limit, Offset, Principal
from src.core.exceptions import BusinessError, ResourceNotFoundError
from src.database.engine import transaction
from src.database.models import (
    ApprovalDecision,
    Customer,
    Message,
    Order,
    Payment,
    ThreadPreference,
    TicketMessage,
    TicketPhoto,
    User,
    now,
)
from src.database.models import ApprovalRequest as A
from src.database.models import Conversation as C
from src.database.models import SupportTicket as T
from src.database.models import Workflow as W
from src.database.repositories import Repository
from src.knowledge.service import authorized
from src.operations_api import _message_out, _staff_emails, ticket_info, visible_thread
from src.protocol.registry import REGISTRY, SERVER
from src.services.approval_policy import Forbidden
from src.services.approvals import expire_due
from src.services.chat import safe_reply, safe_text
from src.services.refund_service import _balance
from src.services.security import customer_identity, require

router = APIRouter(prefix="/v1/dashboard", tags=["Dashboard"])


def focused(s, stmt):
    return s.scalar(select(func.count()).select_from(stmt.subquery()))


@router.get("/counts")
def counts(db: Database, actor: Principal):
    require(actor, "reviews.read")
    expire_due(db, actor)
    with transaction(db) as s:
        scope = actor.scope()
        result = dict(
            tickets=focused(s, select(T.ticket_id).filter_by(**scope, status="open")),
            approvals=focused(s, select(A.id).filter_by(**scope, status="PENDING")),
        )
        if actor.role == "customer":
            result.update(
                active=focused(
                    s,
                    select(Order.order_id)
                    .filter_by(**scope)
                    .where(Order.status.in_(["placed", "shipped"])),
                ),
                name=s.scalar(select(Customer.name).filter_by(**scope)),
            )
        return result


@router.get("/orders")
def orders(
    db: Database,
    actor: Principal,
    offset: Offset = 0,
    limit: Limit = 12,
    search: str = Query("", max_length=80),
):
    from src.database.models import OrderItem

    require(actor, "orders")
    with transaction(db) as s:
        scope = actor.scope()
        items = select(OrderItem).filter_by(**scope)
        stmt = (
            select(Order, Payment)
            .filter_by(**scope)
            .join(Payment)
            .where(Payment.tenant_id == actor.tenant_id, Payment.customer_id == actor.customer_id)
        )
        if search:
            ids = items.where(OrderItem.name.icontains(search, autoescape=True)).with_only_columns(
                OrderItem.order_id
            )
            stmt = stmt.where(
                or_(
                    cast(Order.order_id, String).contains(search, autoescape=True),
                    Order.order_id.in_(ids),
                )
            )
        page = s.execute(
            stmt.order_by(Order.order_date.desc(), Order.order_id).limit(limit).offset(offset)
        ).all()
        products = defaultdict(list)
        for item in s.scalars(items.where(OrderItem.order_id.in_([o.order_id for o, p in page]))):
            products[item.order_id].append(
                dict(name=item.name, quantity=item.quantity, price=str(item.unit_price))
            )
        return dict(
            total=focused(s, stmt),
            items=[
                dict(
                    id=o.order_id,
                    date=o.order_date,
                    status=o.status,
                    payment=p.status,
                    amount=str(o.amount),
                    currency=o.currency,
                    method=p.method,
                    items=products[o.order_id],
                )
                for o, p in page
            ],
        )


@router.get("/orders/{oid}")
def order(db: Database, actor: Principal, oid: int):
    require(actor, "orders")
    with transaction(db) as s:
        repo = Repository(s, customer_identity(actor))
        o = repo.order(oid)
        p = repo.payment(oid)
        try:
            available = str(_balance(repo, o, p))
        except BusinessError:
            available = None
        return dict(
            id=oid,
            date=o.order_date,
            status=o.status,
            payment=p.status,
            payment_id=p.payment_id,
            amount=str(o.amount),
            currency=o.currency,
            method=p.method,
            available=available,
            items=[
                dict(name=i.name, quantity=i.quantity, price=str(i.unit_price))
                for i in repo.items(oid)
            ],
            refunds=[
                dict(id=r.refund_id, amount=str(r.amount), status=r.status, date=r.created_at)
                for r in repo.refunds(oid)
            ],
        )


@router.get("/threads")
def threads(
    db: Database, actor: Principal, search: str = Query("", max_length=80), offset: Offset = 0
):
    require(actor, "chat")
    with transaction(db) as s:
        first = (
            select(Message.body)
            .filter_by(**actor.scope(), role="user")
            .where(Message.conversation_id == C.id)
            .order_by(Message.id)
            .limit(1)
            .scalar_subquery()
        )
        first = func.coalesce(
            select(ThreadPreference.title)
            .where(ThreadPreference.conversation_id == C.id)
            .scalar_subquery(),
            first,
        )
        stmt = select(C, first).filter_by(**actor.scope()).where(visible_thread(C.id))
        if search:
            stmt = stmt.where(first.icontains(search, autoescape=True))
        return [
            dict(id=c.session_id, title=safe_text(title or "Conversation")[:90], date=c.updated_at)
            for c, title in s.execute(stmt.order_by(C.updated_at.desc()).limit(30).offset(offset))
        ]


def steps(w):
    out = w.output or {}
    return [
        dict(
            agent=e.get("agent"),
            tool=e.get("tool"),
            status=e.get("status"),
            duration=e.get("duration_ms"),
            transport=e.get("execution", {}).get("backend"),
            provider=e.get("execution", {}).get("provider"),
            sources=[
                dict(id=v["id"], title=v["title"], section=v.get("section"))
                for v in e.get("execution", {}).get("citations", [])
            ],
        )
        for e in out.get("events", [])
    ]


@router.get("/threads/{sid}")
def thread(db: Database, actor: Principal, sid: str, offset: Offset = 0):
    require(actor, "chat")
    with transaction(db) as s:
        c = s.scalar(
            select(C).filter_by(**actor.scope(), session_id=sid).where(visible_thread(C.id))
        )
        if not c:
            raise ResourceNotFoundError()
        stmt = (
            select(Message, W)
            .filter_by(**actor.scope(), conversation_id=c.id)
            .join(W, Message.workflow_id == W.id)
            .where(W.tenant_id == actor.tenant_id, W.customer_id == actor.customer_id)
        )
        messages = []
        for m, w in s.execute(stmt.order_by(Message.id.desc()).limit(40).offset(offset)):
            out = w.output or {} if m.role == "assistant" else {}
            # A failed edit can link to the original request but never becomes a
            # confirmation prompt. The review endpoint checks current permissions.
            recovery_id = None
            if out and not out.get("approval_id") and (edit := w.settings.get("revision")):
                recovery_id = s.scalar(
                    select(A.id).filter_by(**actor.scope(), conversation_id=c.id, id=edit["id"])
                )
            order = next(
                (e.get("order_id") for e in out.get("events", []) if e.get("order_id")), None
            )
            messages.append(
                dict(
                    role=m.role,
                    text=safe_reply(m.body) if m.role == "assistant" else safe_text(m.body),
                    date=m.created_at,
                    id=m.id,
                    workflow=w.id,
                    order=order,
                    approval=out.get("approval_id"),
                    recovery_id=recovery_id,
                    approval_status=out.get("approval_status"),
                    steps=steps(w) if out else [],
                    duration=out.get("latency_ms"),
                    status=w.status,
                    tokens=out.get("usage", {}).get("total_tokens"),
                )
            )
        return messages[::-1]


@router.get("/inbox")
def inbox(
    db: Database,
    actor: Principal,
    status: Literal["open", "closed", "high", "urgent", "overdue", "unassigned", "all"] = "all",
    assignee: str = Query("", max_length=32),
    search: str = Query("", max_length=80),
    offset: Offset = 0,
):
    require(actor, "tickets.read")
    for_customer = actor.role == "customer"
    if for_customer and (status == "unassigned" or assignee):
        raise Forbidden("Staff filter unavailable.")
    ref = now()
    stmt = select(T).filter_by(**actor.scope())
    if status == "high":
        stmt = stmt.where(T.priority.in_(("high", "urgent")), T.status == "open")
    elif status == "urgent":
        stmt = stmt.where(T.priority == "urgent", T.status == "open")
    elif status == "overdue":
        stmt = stmt.where(T.status == "open", T.sla_due_at.is_not(None), T.sla_due_at < ref)
    elif status == "unassigned":
        stmt = stmt.where(T.status == "open", T.assignee_id.is_(None))
    elif status != "all":
        stmt = stmt.where(T.status == status)
    if assignee == "me":
        stmt = stmt.where(T.assignee_id == actor.user_id)
    elif assignee:
        stmt = stmt.where(T.assignee_id == assignee)
    if search:
        stmt = stmt.where(
            or_(
                T.subject.icontains(search, autoescape=True),
                cast(T.ticket_id, String) == search,
                cast(T.order_id, String) == search,
            )
        )
    with transaction(db) as s:
        rows = list(
            s.scalars(
                stmt.order_by(T.updated_at.desc(), T.ticket_id.desc()).limit(25).offset(offset)
            )
        )
        emails = (
            {}
            if for_customer
            else _staff_emails(s, actor.tenant_id, {t.assignee_id for t in rows if t.assignee_id})
        )
        counts_map = {}
        if rows:
            msg_stmt = (
                select(TicketMessage.ticket_id, func.count(TicketMessage.id))
                .where(
                    TicketMessage.tenant_id == actor.tenant_id,
                    TicketMessage.ticket_id.in_([t.ticket_id for t in rows]),
                )
                .group_by(TicketMessage.ticket_id)
            )
            if for_customer:
                msg_stmt = msg_stmt.where(TicketMessage.visibility == "public")
            counts_map = dict(s.execute(msg_stmt).all())
        return [
            dict(
                **ticket_info(
                    t,
                    assignee_email=emails.get(t.assignee_id),
                    include_staff=not for_customer,
                    at=ref,
                ).model_dump(),
                date=t.created_at,
                updated=t.updated_at,
                customer=t.customer_id,
                message_count=counts_map.get(t.ticket_id, 0),
            )
            for t in rows
        ]


@router.get("/inbox/{tid}")
def case(db: Database, actor: Principal, tid: int):
    require(actor, "tickets.read")
    for_customer = actor.role == "customer"
    with transaction(db) as s:
        t = s.scalar(select(T).filter_by(**actor.scope(), ticket_id=tid))
        if not t:
            raise ResourceNotFoundError()
        scope = dict(tenant_id=t.tenant_id, customer_id=t.customer_id)
        messages = []
        if t.workflow_ref:
            messages = [
                dict(
                    role=m.role,
                    text=safe_reply(m.body) if m.role == "assistant" else safe_text(m.body),
                    date=m.created_at,
                )
                for m in s.scalars(
                    select(Message)
                    .filter_by(**scope, workflow_id=t.workflow_ref)
                    .where(visible_thread(Message.conversation_id))
                    .order_by(Message.id)
                )
            ]
        reply_stmt = select(TicketMessage).filter_by(**scope, ticket_id=t.ticket_id)
        if for_customer:
            reply_stmt = reply_stmt.where(TicketMessage.visibility == "public")
        reply_rows = list(s.scalars(reply_stmt.order_by(TicketMessage.id)))
        reply_emails = (
            {}
            if for_customer or not reply_rows
            else dict(
                s.execute(
                    select(User.id, User.email).where(
                        User.id.in_({m.author_id for m in reply_rows})
                    )
                ).all()
            )
        )
        assignee_emails = (
            {}
            if for_customer or not t.assignee_id
            else _staff_emails(s, t.tenant_id, {t.assignee_id})
        )
        payment = (
            s.scalar(select(Payment).filter_by(**scope, order_id=t.order_id))
            if t.order_id
            else None
        )
        approvals = (
            list(
                s.scalars(
                    select(A.id)
                    .filter_by(**scope, order_id=t.order_id)
                    .order_by(A.created_at.desc())
                    .limit(10)
                )
            )
            if t.order_id
            else []
        )
        return dict(
            has_photo=s.scalar(select(TicketPhoto.ticket_id).filter_by(**scope, ticket_id=tid))
            is not None,
            kind=(t.details or {}).get("kind", "support"),
            ticket=ticket_info(
                t,
                assignee_email=assignee_emails.get(t.assignee_id),
                include_staff=not for_customer,
            ).model_dump(),
            messages=messages,
            replies=[
                _message_out(
                    m, author_email=reply_emails.get(m.author_id), for_customer=for_customer
                ).model_dump()
                for m in reply_rows
            ],
            customer=s.scalar(select(Customer.name).filter_by(**scope)),
            payment=payment.payment_id if payment else None,
            payment_status=payment.status if payment else None,
            approvals=approvals,
        )


@router.get("/library")
def library(actor: Principal):
    require(actor, "chat" if actor.role == "customer" else "cases")
    from src.core.config import ROOT

    docs = []
    for filename, d in authorized(actor).items():
        lines = (ROOT / "knowledge" / filename).read_text(encoding="utf8").splitlines()
        fields = dict(
            line[2:].split(": ", 1) for line in lines if line.startswith("- ") and ": " in line
        )
        docs.append(
            dict(
                id=d.id,
                title=d.title,
                version=d.version,
                section=d.section,
                text=d.text,
                access=d.access,
                department=fields["Department"],
                date=fields["Effective date"],
            )
        )
    return dict(provider=os.getenv("RESOLVE_KNOWLEDGE_PROVIDER", "local_faq"), docs=docs)


@router.get("/tools")
def tools(actor: Principal):
    from src.services.security import ROLES

    require(actor, "chat")
    return dict(
        server=SERVER,
        transport=os.getenv("RESOLVE_TOOL_TRANSPORT", "direct"),
        tools=[
            dict(name=k, description=v.description, permission=v.permission, read_only=v.read_only)
            for k, v in REGISTRY.items()
            if actor.role in v.roles and v.permission in ROLES[actor.role]
        ],
    )


@router.get("/activity")
def activity(
    db: Database, actor: Principal, offset: Offset = 0, search: str = Query("", max_length=40)
):
    require(actor, "metrics")
    with transaction(db) as s:
        stmt = (
            select(W)
            .filter_by(tenant_id=actor.tenant_id)
            .where(W.id.startswith(search, autoescape=True))
        )
        rows = []
        for w in s.scalars(stmt.order_by(W.created_at.desc()).limit(25).offset(offset)):
            out = w.output or {}
            details = w.settings.get("inference", {})
            calls = details.get("calls", [])
            rows.append(
                dict(
                    id=w.id,
                    conversation=w.conversation_id,
                    status=w.status,
                    mode=w.settings.get("mode"),
                    route=details.get("route"),
                    inference=details,
                    model=calls[-1]["model"] if calls else None,
                    date=w.created_at,
                    updated=w.updated_at,
                    duration=out.get("latency_ms"),
                    tokens=out.get("usage", {}).get("total_tokens"),
                    retries=out.get("retries"),
                    error=w.error
                    or next((c["error"] for c in reversed(calls) if c["error"]), None),
                    steps=steps(w),
                )
            )
        return rows


@router.get("/analytics")
def analytics(db: Database, actor: Principal, days: int = Query(30, ge=1, le=365)):
    require(actor, "metrics")
    expire_due(db, actor)
    start = now().replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=days - 1)
    series = {
        (start + timedelta(days=i)).date().isoformat(): dict(tickets=0, refunds=0)
        for i in range(days)
    }
    priority = Counter()
    status = Counter()
    totals = Counter()
    values = defaultdict(Decimal)
    times = []
    with transaction(db) as s:
        for at, state, level in s.execute(
            select(T.created_at, T.status, T.priority).where(
                T.tenant_id == actor.tenant_id, T.created_at >= start
            )
        ):
            series[at.date().isoformat()]["tickets"] += 1
            totals["tickets"] += 1
            totals["open"] += int(state == "open")
            priority[level.capitalize() if level in ("urgent", "high") else "Normal"] += 1
        for a, d in s.execute(
            select(A, ApprovalDecision)
            .outerjoin(ApprovalDecision, A.id == ApprovalDecision.approval_id)
            .where(A.tenant_id == actor.tenant_id, A.created_at >= start)
        ):
            status[a.status] += 1
            if d and d.action in ("approve", "confirm"):
                times.append((d.created_at - a.created_at).total_seconds())
                values[a.currency] += a.amount
            if a.status == "COMPLETED" and a.executed_at:
                series[a.executed_at.date().isoformat()]["refunds"] += 1
    return dict(
        series=[dict(date=k, **v) for k, v in series.items()],
        priority=priority,
        status=status,
        tickets=totals["tickets"],
        open=totals["open"],
        pending=status["PENDING"],
        approved=len(times),
        rejected=status["REJECTED"],
        average=sum(times) / len(times) if times else None,
        values={k: str(v) for k, v in values.items()},
    )


@router.get("/inference")
def inference(db: Database, actor: Principal, days: int = Query(30, ge=1, le=365)):
    from src.workflows.telemetry import aggregate

    require(actor, "metrics")
    start = now().replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=days - 1)
    with transaction(db) as s:
        rows = s.scalars(
            select(W.settings["inference"])
            .where(
                W.tenant_id == actor.tenant_id,
                W.created_at >= start,
                W.settings["inference"]["workflow"].as_string().is_not(None),
            )
            .order_by(W.created_at.desc(), W.id.desc())
            .limit(500)
        )
        return aggregate([r for r in rows if r])
