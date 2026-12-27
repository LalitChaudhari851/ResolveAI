"""Safe views over owned and tenant-wide operational data."""

from datetime import UTC, datetime
from decimal import Decimal
from hashlib import sha256
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from src.auth_api import Database, Limit, Offset, Principal, allowed
from src.core.config import default_sla_due
from src.core.exceptions import IdempotencyConflictError, InvalidRequestError, ResourceNotFoundError
from src.database.engine import transaction
from src.database.models import (
    ApprovalEvent,
    Conversation,
    IdempotencyRecord,
    Membership,
    Order,
    Payment,
    SupportTicket,
    ThreadPreference,
    TicketMessage,
    User,
    now,
)
from src.services.approval_policy import Actor, Forbidden
from src.services.approval_queries import metrics
from src.services.chat import safe_text
from src.services.security import audit, check_actor, require

router = APIRouter(prefix="/v1", tags=["Operations"])
Cases = Annotated[Actor, Depends(allowed("cases"))]
Priority = Literal["normal", "high", "urgent"]
Visibility = Literal["public", "internal"]


class OrderInfo(BaseModel):
    order_id: int
    status: str
    amount: Decimal
    currency: str
    payment_status: str


class Ticket(BaseModel):
    ticket_id: int
    order_id: int | None
    subject: str
    status: str
    priority: Priority
    next_action: str | None
    assignee_id: str | None = None
    assignee_email: str | None = None
    sla_due_at: datetime | None = None
    sla_manual: bool = False
    first_response_at: datetime | None = None
    overdue: bool = False


class TicketChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["open", "closed"] | None = None
    priority: Priority | None = None
    assignee_id: str | None = Field(default=None, min_length=1, max_length=32)
    sla_due_at: datetime | None = None


class StaffMember(BaseModel):
    id: str
    email: str
    role: Literal["support", "manager"]


class TicketMessageIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, strict=True)
    body: str = Field(min_length=1, max_length=4000)
    visibility: Visibility = "public"


class TicketMessageOut(BaseModel):
    id: int
    ticket_id: int
    author_id: str | None
    author_role: Literal["customer", "support", "manager"]
    author_label: str
    visibility: Visibility
    body: str
    created_at: datetime


class Audit(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    approval_id: str
    status: str
    actor: str
    role: str
    created_at: datetime
    refund_id: int | None


@router.get("/orders")
def orders(
    db: Database, actor: Principal, offset: Offset = 0, limit: Limit = 50
) -> list[OrderInfo]:
    require(actor, "orders")
    with transaction(db) as s:
        stmt = (
            select(Order, Payment)
            .join(Payment)
            .where(
                Order.tenant_id == actor.tenant_id,
                Order.customer_id == actor.customer_id,
                Payment.tenant_id == actor.tenant_id,
                Payment.customer_id == actor.customer_id,
            )
        )
        return [
            OrderInfo(
                order_id=o.order_id,
                status=o.status,
                amount=o.amount,
                currency=o.currency,
                payment_status=p.status,
            )
            for o, p in s.execute(stmt.order_by(Order.order_id).limit(limit).offset(offset))
        ]


def visible_thread(column):
    return column.not_in(
        select(ThreadPreference.conversation_id).where(ThreadPreference.deleted_at.is_not(None))
    )


@router.get("/conversations")
def conversations(
    db: Database, actor: Principal, offset: Offset = 0, limit: Limit = 50
) -> list[str]:
    require(actor, "chat")
    with transaction(db) as s:
        return list(
            s.scalars(
                select(Conversation.session_id)
                .filter_by(**actor.scope())
                .where(visible_thread(Conversation.id))
                .order_by(Conversation.updated_at.desc())
                .offset(offset)
                .limit(limit)
            )
        )


def is_overdue(row: SupportTicket, at: datetime | None = None) -> bool:
    ref = at or now()
    return row.status == "open" and row.sla_due_at is not None and row.sla_due_at < ref


def ticket_info(
    row: SupportTicket,
    *,
    assignee_email: str | None = None,
    include_staff: bool = True,
    at: datetime | None = None,
) -> Ticket:
    return Ticket(
        ticket_id=row.ticket_id,
        order_id=row.order_id,
        subject=safe_text(row.subject),
        priority=row.priority,
        next_action=safe_text(str((row.details or {}).get("next_action") or ""))[:150] or None,
        status=row.status,
        assignee_id=row.assignee_id if include_staff else None,
        assignee_email=assignee_email if include_staff else None,
        sla_due_at=row.sla_due_at,
        sla_manual=row.sla_manual if include_staff else False,
        first_response_at=row.first_response_at,
        overdue=is_overdue(row, at),
    )


def _staff_emails(s, tenant_id: int, user_ids: set[str]) -> dict[str, str]:
    ids = {uid for uid in user_ids if uid}
    if not ids:
        return {}
    return dict(
        s.execute(
            select(User.id, User.email)
            .join(Membership, Membership.user_id == User.id)
            .where(Membership.tenant_id == tenant_id, User.id.in_(ids))
        ).all()
    )


def _message_out(
    m: TicketMessage, *, author_email: str | None, for_customer: bool
) -> TicketMessageOut:
    if for_customer:
        label = "You" if m.author_role == "customer" else "Support team"
    else:
        label = author_email or m.author_role.capitalize()
    return TicketMessageOut(
        id=m.id,
        ticket_id=m.ticket_id,
        author_id=m.author_id if (not for_customer or m.author_role == "customer") else None,
        author_role=m.author_role,
        author_label=label,
        visibility=m.visibility,
        body=safe_text(m.body),
        created_at=m.created_at,
    )


@router.get("/operations/staff")
def staff(db: Database, actor: Cases) -> list[StaffMember]:
    with transaction(db) as s:
        rows = s.execute(
            select(User.id, User.email, Membership.role)
            .join(Membership, Membership.user_id == User.id)
            .where(
                Membership.tenant_id == actor.tenant_id,
                Membership.active.is_(True),
                User.active.is_(True),
                Membership.role.in_(("support", "manager")),
            )
            .order_by(User.email)
        ).all()
        return [StaffMember(id=uid, email=email, role=role) for uid, email, role in rows]


@router.get("/operations/tickets")
def tickets(db: Database, actor: Cases, offset: Offset = 0, limit: Limit = 50) -> list[Ticket]:
    with transaction(db) as s:
        rows = list(
            s.scalars(
                select(SupportTicket)
                .filter_by(tenant_id=actor.tenant_id)
                .order_by(SupportTicket.ticket_id.desc())
                .offset(offset)
                .limit(limit)
            )
        )
        emails = _staff_emails(s, actor.tenant_id, {t.assignee_id for t in rows if t.assignee_id})
        ref = now()
        return [ticket_info(t, assignee_email=emails.get(t.assignee_id), at=ref) for t in rows]


@router.patch("/operations/tickets/{tid}")
def update_ticket(db: Database, actor: Cases, tid: int, body: TicketChange) -> Ticket:
    fields = body.model_fields_set
    if not fields:
        raise InvalidRequestError("Provide at least one field to update.")
    with transaction(db, write=True) as s:
        check_actor(s, actor, "tickets.manage", True)
        t = s.scalar(
            select(SupportTicket)
            .filter_by(tenant_id=actor.tenant_id, ticket_id=tid)
            .with_for_update()
        )
        if not t:
            raise ResourceNotFoundError()
        changed = []
        if "assignee_id" in fields:
            if body.assignee_id is None:
                t.assignee_id = None
                changed.append("unassigned")
            else:
                valid = s.execute(
                    select(User.id)
                    .join(Membership, Membership.user_id == User.id)
                    .where(
                        User.id == body.assignee_id,
                        User.active.is_(True),
                        Membership.tenant_id == actor.tenant_id,
                        Membership.active.is_(True),
                        Membership.role.in_(("support", "manager")),
                    )
                ).first()
                if not valid:
                    raise InvalidRequestError(
                        "Assignee must be an active staff member in this workspace."
                    )
                t.assignee_id = body.assignee_id
                changed.append("assignee")
        was_closed = t.status == "closed"
        reopened = False
        if "status" in fields:
            if body.status is None:
                raise InvalidRequestError("Status cannot be null.")
            t.status = body.status
            reopened = was_closed and t.status == "open"
            changed.append(f"status={t.status}")
        if "priority" in fields:
            if body.priority is None:
                raise InvalidRequestError("Priority cannot be null.")
            t.priority = body.priority
            changed.append(f"priority={t.priority}")
            if (
                "sla_due_at" not in fields
                and not t.sla_manual
                and not reopened
                and t.status == "open"
            ):
                t.sla_due_at = default_sla_due(t.priority, t.created_at)
        if reopened and "sla_due_at" not in fields:
            t.sla_due_at = default_sla_due(t.priority, now())
            t.sla_manual = False
            changed.append("sla=reopened")
        if "sla_due_at" in fields:
            if body.sla_due_at is None:
                t.sla_manual = False
                t.sla_due_at = (
                    default_sla_due(t.priority, now() if reopened else t.created_at)
                    if t.status == "open"
                    else None
                )
                changed.append("sla=default")
            else:
                due = body.sla_due_at
                if due.utcoffset() is None:
                    raise InvalidRequestError("SLA due date must include a timezone offset.")
                t.sla_due_at = due.astimezone(UTC)
                t.sla_manual = True
                changed.append("sla=manual")
        t.updated_at = now()
        audit(
            s,
            "ticket.updated",
            actor.tenant_id,
            actor.user_id,
            "ticket",
            str(tid),
            reason=",".join(changed)[:64] or "updated",
        )
        emails = _staff_emails(s, actor.tenant_id, {t.assignee_id} if t.assignee_id else set())
        return ticket_info(t, assignee_email=emails.get(t.assignee_id))


@router.get("/tickets/{tid}/messages")
def list_ticket_messages(
    db: Database, actor: Principal, tid: int, offset: Offset = 0, limit: Limit = 50
) -> list[TicketMessageOut]:
    require(actor, "tickets.read")
    for_customer = actor.role == "customer"
    with transaction(db) as s:
        t = s.scalar(select(SupportTicket).filter_by(**actor.scope(), ticket_id=tid))
        if not t:
            raise ResourceNotFoundError()
        stmt = select(TicketMessage).filter_by(
            tenant_id=t.tenant_id, customer_id=t.customer_id, ticket_id=t.ticket_id
        )
        if for_customer:
            stmt = stmt.where(TicketMessage.visibility == "public")
        rows = list(s.scalars(stmt.order_by(TicketMessage.id).offset(offset).limit(limit)))
        emails = (
            {}
            if for_customer
            else dict(
                s.execute(
                    select(User.id, User.email).where(User.id.in_({m.author_id for m in rows}))
                ).all()
            )
            if rows
            else {}
        )
        return [
            _message_out(m, author_email=emails.get(m.author_id), for_customer=for_customer)
            for m in rows
        ]


@router.post("/tickets/{tid}/messages", status_code=201)
def post_ticket_message(
    db: Database,
    actor: Principal,
    tid: int,
    body: TicketMessageIn,
    idempotency_key: Annotated[str | None, Header(min_length=1, max_length=128)] = None,
) -> TicketMessageOut:
    require(actor, "tickets.read")
    if actor.role == "customer" and body.visibility == "internal":
        raise Forbidden("Customers cannot post internal notes.")
    for_customer = actor.role == "customer"
    with transaction(db, write=True) as s:
        check_actor(s, actor, "tickets.read", True)
        t = s.scalar(
            select(SupportTicket).filter_by(**actor.scope(), ticket_id=tid).with_for_update()
        )
        if not t:
            raise ResourceNotFoundError()
        # The ticket row serializes retries. Persist only the message ID so
        # replay uses current permissions and never caches private note text.
        email = None if for_customer else s.scalar(select(User.email).filter_by(id=actor.user_id))
        if idempotency_key:
            key = dict(
                tenant_id=t.tenant_id,
                customer_id=t.customer_id,
                operation="ticket.message",
                key=sha256(f"{tid}:{actor.user_id}:{idempotency_key}".encode()).hexdigest(),
            )
            digest = sha256(body.model_dump_json().encode()).hexdigest()
            previous = s.get(IdempotencyRecord, key)
            if previous:
                if previous.fingerprint != digest:
                    raise IdempotencyConflictError()
                saved = s.scalar(
                    select(TicketMessage).filter_by(
                        tenant_id=t.tenant_id,
                        customer_id=t.customer_id,
                        ticket_id=tid,
                        author_id=actor.user_id,
                        id=int(previous.response),
                        visibility=body.visibility,
                    )
                )
                if not saved:
                    raise ResourceNotFoundError()
                return _message_out(saved, author_email=email, for_customer=for_customer)
        ts = now()
        msg = TicketMessage(
            tenant_id=t.tenant_id,
            customer_id=t.customer_id,
            ticket_id=t.ticket_id,
            author_id=actor.user_id,
            author_role=actor.role,
            visibility=body.visibility,
            body=body.body,
            created_at=ts,
        )
        s.add(msg)
        reopened = False
        if for_customer and t.status == "closed":
            t.status = "open"
            reopened = True
            t.sla_due_at = default_sla_due(t.priority, ts)
            t.sla_manual = False
        if not for_customer and body.visibility == "public" and t.first_response_at is None:
            t.first_response_at = ts
        t.updated_at = ts
        s.flush()
        reason = (
            "internal"
            if body.visibility == "internal"
            else ("public:reopened" if reopened else "public")
        )
        audit(
            s,
            "ticket.note" if body.visibility == "internal" else "ticket.reply",
            actor.tenant_id,
            actor.user_id,
            "ticket",
            str(tid),
            reason=reason,
        )
        if idempotency_key:
            s.add(IdempotencyRecord(**key, fingerprint=digest, response=str(msg.id)))
        return _message_out(msg, author_email=email, for_customer=for_customer)


@router.get("/operations/audit")
def operational_audit(
    db: Database, actor: Principal, offset: Offset = 0, limit: Limit = 50
) -> list[Audit]:
    require(actor, "operations.audit")
    with transaction(db) as s:
        return [
            Audit.model_validate(row)
            for row in s.scalars(
                select(ApprovalEvent)
                .filter_by(tenant_id=actor.tenant_id)
                .order_by(ApprovalEvent.id.desc())
                .offset(offset)
                .limit(limit)
            )
        ]


class Metrics(BaseModel):
    total: int
    pending: int
    approved: int
    rejected: int
    expired: int
    completed: int
    rejection_rate: float | None
    average_seconds: float | None
    values: dict[str, Decimal]


@router.get("/operations/metrics", response_model=Metrics)
def dashboard_metrics(db: Database, actor: Principal):
    require(actor, "metrics")
    return metrics(db, actor)
