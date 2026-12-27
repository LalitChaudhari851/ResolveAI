"""One committed reservation or simulated refund per logical command."""

import json
from decimal import Decimal
from hashlib import sha256
from uuid import uuid4

from pydantic import TypeAdapter, ValidationError
from sqlalchemy import Engine
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from src.core.config import Identity
from src.core.exceptions import (
    DatabaseOperationError,
    DuplicateRefundError,
    IdempotencyConflictError,
    InsufficientRefundBalanceError,
    InvalidPaymentStateError,
    InvalidRequestError,
    RefundNotEligibleError,
)
from src.database.engine import transaction
from src.database.models import AuditEvent, IdempotencyRecord, Refund
from src.database.repositories import Repository
from src.schemas.refund import Key, RefundRequest, RefundResult

KEY = TypeAdapter(Key)
CENT = Decimal("0.01")


def _balance(repo, order, payment):
    if order.status != "delivered":
        if order.status in {"placed", "shipped"} and payment.status == "paid":
            raise RefundNotEligibleError(
                "Only delivered orders are refund-eligible. Contact support for help before delivery."
            )
        raise RefundNotEligibleError()
    refunds = repo.refunds(order.order_id)
    if any(r.status == "requested" for r in refunds) or payment.status == "refunded":
        raise DuplicateRefundError()
    if payment.status not in {"paid", "partially_refunded"}:
        raise InvalidPaymentStateError()
    settled = sum((r.amount for r in refunds if r.status == "completed"), Decimal("0.00"))
    if (
        settled != payment.refunded
        or payment.currency != order.currency
        or payment.amount != order.amount
    ):
        raise InvalidPaymentStateError()
    return payment.amount - settled


def eligibility(engine: Engine, identity: Identity, order_id: int) -> Decimal:
    with transaction(engine) as db:
        repo = Repository(db, identity)
        return _balance(repo, repo.order(order_id), repo.payment(order_id))


def _claim(db, owner, command, operation, key):
    try:
        KEY.validate_python(key, strict=True)
    except ValidationError:
        raise InvalidRequestError() from None
    data = command.model_dump(mode="json")
    if command.amount is not None:
        data["amount"] = str(command.amount.quantize(CENT))
    digest = sha256(json.dumps(data, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    scope = dict(**owner, operation=operation, key=key)
    insert = postgres_insert if db.get_bind().dialect.name == "postgresql" else sqlite_insert
    stmt = insert(IdempotencyRecord).values(**scope, fingerprint=digest).on_conflict_do_nothing()
    created = db.execute(stmt.returning(IdempotencyRecord.key)).scalar_one_or_none()
    record = db.get(IdempotencyRecord, scope)
    if record.fingerprint != digest:
        raise IdempotencyConflictError()
    if created is None and not record.response:
        raise DatabaseOperationError()
    return record


def _apply(engine, identity, command, key, *, reserve):
    from src.services.approval_policy import Forbidden, demo_enabled

    # Direct settlement and legacy reservations are isolated fixture operations.
    if identity.user_id or not demo_enabled():
        raise Forbidden()
    with transaction(engine, write=True) as db:
        return apply_locked(db, identity, command, key, reserve=reserve)


def apply_locked(db, identity, command, key, *, reserve, reference=None):
    """Internal transaction primitive. Callers enforce authorization before settlement."""
    operation = "refund.request" if reserve else "refund.mock"
    repo = Repository(db, identity)
    # Same lock order as payment processing. Authorization also precedes replay.
    order = repo.order(command.order_id, lock=True)
    payment = repo.payment(command.order_id, lock=True)
    record = _claim(db, repo.owner, command, operation, key)
    if record.response:
        return RefundResult.model_validate_json(record.response)
    remaining = _balance(repo, order, payment)
    if command.currency is not None and command.currency != payment.currency:
        raise InvalidRequestError("Currency does not match the payment.")
    amount = remaining if command.amount is None else command.amount.quantize(CENT)
    if amount <= 0 or amount > remaining:
        raise InsufficientRefundBalanceError()
    refund = Refund(
        **repo.owner,
        order_id=order.order_id,
        payment_id=payment.payment_id,
        reference=reference or uuid4().hex,
        payment_amount=payment.amount,
        currency=payment.currency,
        amount=amount,
        reason=command.reason,
        status="requested" if reserve else "completed",
    )
    db.add(refund)
    if not reserve:
        payment.refunded += amount
        payment.status = "refunded" if amount == remaining else "partially_refunded"
    db.flush()
    db.add(
        AuditEvent(
            **repo.owner,
            order_id=order.order_id,
            operation=operation,
            reference=refund.reference,
        )
    )
    result = RefundResult(
        order_id=order.order_id,
        refund_id=refund.refund_id,
        amount=amount,
        currency=payment.currency,
        status=refund.status,
    )
    record.response = result.model_dump_json()
    return result


def request_refund(
    engine: Engine, identity: Identity, command: RefundRequest, key: str
) -> RefundResult:
    """Agent-compatible pending request. Never issue funds from a model tool."""
    return _apply(engine, identity, command, key, reserve=True)


def simulate_refund(
    engine: Engine, identity: Identity, command: RefundRequest, key: str
) -> RefundResult:
    """Direct local sandbox command only. No external payment API."""
    return _apply(engine, identity, command, key, reserve=False)
