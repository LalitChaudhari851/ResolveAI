"""Safe views over owned and tenant-wide operational data."""

from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select

from src.auth_api import Database, Limit, Offset, Principal, allowed
from src.core.exceptions import ResourceNotFoundError
from src.database.engine import transaction
from src.database.models import ApprovalEvent, Conversation, Order, Payment, SupportTicket
from src.services.approval_policy import Actor
from src.services.approval_queries import metrics
from src.services.chat import safe_text
from src.services.security import audit, check_actor, require

router = APIRouter(prefix="/v1", tags=["Operations"])
Cases = Annotated[Actor, Depends(allowed("cases"))]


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

    priority: Literal["normal", "high"]
    next_action: str | None


class TicketChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["open", "closed"]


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
                .order_by(Conversation.updated_at.desc())
                .offset(offset)
                .limit(limit)
            )
        )


def ticket_info(row):
    return Ticket(
        ticket_id=row.ticket_id,
        order_id=row.order_id,
        subject=safe_text(row.subject),
        priority="high" if (row.details or {}).get("priority") == "high" else "normal",
        next_action=safe_text(str((row.details or {}).get("next_action") or ""))[:150] or None,
        status=row.status,
    )


@router.get("/operations/tickets")
def tickets(db: Database, actor: Cases, offset: Offset = 0, limit: Limit = 50) -> list[Ticket]:
    with transaction(db) as s:
        rows = s.scalars(
            select(SupportTicket)
            .filter_by(tenant_id=actor.tenant_id)
            .order_by(SupportTicket.ticket_id.desc())
            .offset(offset)
            .limit(limit)
        )
        return [ticket_info(t) for t in rows]


@router.patch("/operations/tickets/{tid}")
def update_ticket(db: Database, actor: Cases, tid: int, body: TicketChange) -> Ticket:
    with transaction(db, write=True) as s:
        check_actor(s, actor, "tickets.manage", True)
        t = s.scalar(
            select(SupportTicket)
            .filter_by(tenant_id=actor.tenant_id, ticket_id=tid)
            .with_for_update()
        )
        if not t:
            raise ResourceNotFoundError()
        t.status = body.status
        audit(
            s, "ticket.updated", actor.tenant_id, actor.user_id, "ticket", str(tid), reason=t.status
        )
        return ticket_info(t)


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
