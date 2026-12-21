"""Owner-scoped queue, safe review evidence and aggregate dashboard values."""

from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict
from sqlalchemy import func, select

from src.core.exceptions import BusinessError, InvalidRequestError
from src.database.engine import transaction
from src.database.models import ApprovalDecision, ApprovalEvent, Workflow, now
from src.database.models import ApprovalRequest as A
from src.database.repositories import Repository
from src.services import approvals
from src.services.approvals import find, owner, resume_review
from src.services.refund_service import _balance

Status = Literal[
    "PENDING",
    "APPROVED",
    "EXECUTING",
    "REJECTED",
    "CANCELLED",
    "EXPIRED",
    "COMPLETED",
    "FAILED",
    "REVALIDATION_FAILED",
]


class Summary(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    customer_id: int
    workflow_id: str
    status: Status
    version: int
    order_id: int
    amount: Decimal
    currency: str
    level: str
    risk: str
    created_at: datetime
    expires_at: datetime
    outcome: str
    refund_id: int | None


class Detail(Summary):
    operation: str
    payment_id: int
    reason: str
    balance: Decimal
    current_balance: Decimal
    payment_status: str
    order_status: str
    eligible: bool
    executed_at: datetime | None
    workflow_status: str
    can_decide: bool
    exposure: Decimal
    actions: list[str]
    products: list[str]


class History(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    version: int
    status: Status
    previous: str | None
    role: str
    reason: str
    created_at: datetime
    refund_id: int | None


class Page(BaseModel):
    items: list[Summary]
    total: int
    offset: int


def queue(
    engine,
    actor,
    status=None,
    offset=0,
    limit=25,
    since=None,
    until=None,
    search=None,
    minimum=None,
    maximum=None,
    sort="newest",
):
    stmt = select(A).filter_by(**actor.scope())
    if status:
        stmt = stmt.where(A.status == status)
    if (
        (since and not since.tzinfo)
        or (until and not until.tzinfo)
        or (since and until and since >= until)
    ):
        raise InvalidRequestError()
    if since:
        stmt = stmt.where(A.created_at >= since)
    if until:
        stmt = stmt.where(A.created_at < until)
    if minimum is not None:
        stmt = stmt.where(A.amount >= minimum)
    if maximum is not None:
        stmt = stmt.where(A.amount <= maximum)
    if search:
        stmt = stmt.where(
            A.order_id == int(search)
            if search.isascii() and search.isdigit() and len(search) <= 9
            else A.id.startswith(search, autoescape=True)
        )
    with transaction(engine) as db:
        total = db.scalar(select(func.count()).select_from(stmt.subquery()))
        rows = db.scalars(
            stmt.order_by(
                {"oldest": A.created_at, "highest": A.amount.desc(), "lowest": A.amount}.get(
                    sort, A.created_at.desc()
                ),
                A.id,
            )
            .offset(offset)
            .limit(limit)
        )
        return Page(items=[Summary.model_validate(a) for a in rows], total=total, offset=offset)


def detail(engine, actor, aid):
    with transaction(engine) as db:
        a = find(db, actor, aid)
        repo = Repository(db, owner(a))
        order = repo.order(a.order_id)
        payment = repo.payment(a.order_id)
        try:
            eligible = _balance(repo, order, payment) >= a.amount
        except BusinessError:
            eligible = False
        w = db.scalar(select(Workflow).filter_by(**repo.owner, id=a.workflow_id))
        actions = []
        for action in ("confirm", "cancel", "approve", "reject"):
            try:
                approvals.authorize(a, actor, action)
                actions.append(action)
            except BusinessError:
                pass
        return Detail(
            actions=actions,
            products=[i.name for i in repo.items(a.order_id)],
            exposure=approvals.cumulative(db, approvals.Policy.load(), payment, Decimal("0")),
            **Summary.model_validate(a).model_dump(),
            operation=a.operation,
            payment_id=a.payment_id,
            reason=a.reason,
            balance=a.balance,
            current_balance=payment.amount - payment.refunded,
            payment_status=payment.status,
            order_status=order.status,
            eligible=eligible,
            executed_at=a.executed_at,
            workflow_status=w.status,
            can_decide=bool(
                w.status == "waiting"
                and a.checkpoint_id
                and a.status == "PENDING"
                and now() < a.expires_at
            ),
        )


def history(engine, actor, aid):
    with transaction(engine) as db:
        a = find(db, actor, aid)
        return [
            History.model_validate(r)
            for r in db.scalars(
                select(ApprovalEvent)
                .filter_by(**owner(a).model_dump(), approval_id=aid)
                .order_by(ApprovalEvent.version)
            )
        ]


def metrics(engine, actor):
    with transaction(engine) as db:
        stmt = select(A, ApprovalDecision).outerjoin(
            ApprovalDecision, A.id == ApprovalDecision.approval_id
        )
        for k, v in actor.scope().items():
            stmt = stmt.where(getattr(A, k) == v)
        counts = {}
        values = {}
        times = []
        rejected = 0
        for a, d in db.execute(stmt):
            counts[a.status] = counts.get(a.status, 0) + 1
            if d and d.action in {"approve", "confirm"}:
                times.append((d.created_at - a.created_at).total_seconds())
                values[a.currency] = values.get(a.currency, Decimal("0.00")) + a.amount
            if d and d.action == "reject":
                rejected += 1
        return dict(
            total=sum(counts.values()),
            pending=counts.get("PENDING", 0),
            approved=len(times),
            rejected=rejected,
            expired=counts.get("EXPIRED", 0),
            completed=counts.get("COMPLETED", 0),
            rejection_rate=rejected / (rejected + len(times)) if rejected + len(times) else None,
            average_seconds=sum(times) / len(times) if times else None,
            values=values,
        )


def expire_due(engine, actor):
    with transaction(engine) as db:
        ids = list(
            db.scalars(
                select(A.id)
                .filter_by(**actor.scope())
                .where(A.status.in_(["PENDING", "APPROVED"]), A.expires_at <= approvals.now())
                .limit(100)
            )
        )
    for aid in ids:
        resume_review(engine, actor, aid)
    return len(ids)
