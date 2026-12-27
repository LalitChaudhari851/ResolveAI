"""Scoped read models and deterministic synthetic payment capture."""

import json
from decimal import Decimal
from hashlib import sha256

from sqlalchemy import Engine

from src.core.config import Identity
from src.core.exceptions import (
    IdempotencyConflictError,
    InvalidPaymentStateError,
    InvalidRequestError,
)
from src.database.engine import transaction
from src.database.models import AuditEvent, IdempotencyRecord
from src.database.repositories import Repository


def money(value: Decimal):
    return format(value, ".2f")


def cancellation_eligible(status, payment):
    return status == "placed" and payment in {"pending", "failed"}


class Commerce:
    def __init__(self, engine: Engine, identity: Identity):
        self.engine = engine
        self.identity = identity

    def order(self, order_id: int, *, details=False):
        with transaction(self.engine) as db:
            repo = Repository(db, self.identity)
            order = repo.order(order_id)
            data = {"order_id": order_id, "status": order.status}
            if details:
                data.update(
                    customer_name=order.recipient,
                    item=", ".join(i.name for i in repo.items(order_id)),
                    order_date=order.order_date.isoformat(),
                    amount=money(order.amount),
                    currency=order.currency,
                )
            return data

    def payment(self, order_id: int):
        with transaction(self.engine) as db:
            payment = Repository(db, self.identity).payment(order_id)
            return dict(
                order_id=order_id,
                status=payment.status,
                method=payment.method,
                amount=money(payment.amount),
                currency=payment.currency,
            )

    def pay(self, order_id: int, method: str, *, workflow_key: str | None = None):
        if method not in {"card", "paypal"}:
            raise InvalidRequestError("Unsupported payment method.")
        with transaction(self.engine, write=True) as db:
            from src.services.security import audit, check_owner

            check_owner(db, self.identity, "payments", True)
            repo = Repository(db, self.identity)
            order = repo.order(order_id, lock=True)
            payment = repo.payment(order_id, lock=True)
            # Both row locks precede replay. Workflow keys are server-generated.
            if workflow_key:
                scope = dict(**repo.owner, operation="payment.mock", key=workflow_key)
                fingerprint = sha256(f"{order_id}:{method}".encode()).hexdigest()
                record = db.get(IdempotencyRecord, scope)
                if record:
                    if record.fingerprint != fingerprint or not record.response:
                        raise IdempotencyConflictError()
                    return json.loads(record.response)
            if order.status == "cancelled" or payment.status != "pending":
                raise InvalidPaymentStateError(
                    "Only pending payments for active orders may be processed."
                )
            if self.identity.user_id:
                audit(
                    db,
                    "payment.captured",
                    self.identity.tenant_id,
                    self.identity.user_id,
                    "order",
                    str(order_id),
                )
            payment.method = method
            payment.status = "paid"
            db.add(
                AuditEvent(
                    **repo.owner,
                    order_id=order_id,
                    operation="payment.mock",
                    reference=payment.reference,
                )
            )
            receipt = dict(success=True, order_id=order_id, status="paid", method=method)
            if workflow_key:
                db.add(
                    IdempotencyRecord(
                        **scope, fingerprint=fingerprint, response=json.dumps(receipt)
                    )
                )
            return receipt
