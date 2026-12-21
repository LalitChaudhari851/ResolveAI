"""Compatibility adapters. Scope is chosen exclusively by the server."""

import logging
from contextlib import contextmanager
from contextvars import ContextVar
from uuid import uuid4

from pydantic import ValidationError

from src.backend.db import init_db
from src.core.config import demo_identity
from src.core.exceptions import BusinessError, DatabaseOperationError, ResourceNotFoundError
from src.database.engine import default_engine
from src.schemas.refund import RefundRequest
from src.services.commerce import Commerce
from src.services.refund_service import eligibility, request_refund

logger = logging.getLogger("support_agent.tools")
_engine = None


def configure_db(engine):
    """Explicit legacy SQLite fixture hook."""
    global _engine
    if engine.dialect.name == "sqlite":
        init_db(engine)
    _engine = engine


_scope = ContextVar("support_scope", default=None)


@contextmanager
def tool_scope(db, principal):
    token = _scope.set((db, principal))
    try:
        yield
    finally:
        _scope.reset(token)


def identity():
    from src.services.approval_policy import Forbidden, demo_enabled

    if _scope.get():
        from src.database.engine import transaction
        from src.services.security import check_owner

        db, principal = _scope.get()
        with transaction(db) as s:
            check_owner(s, principal, "chat")
        return principal
    if demo_enabled():
        return demo_identity()
    raise Forbidden()


def engine():
    if _scope.get():
        return _scope.get()[0]
    return _engine if _engine is not None else default_engine()


def _read(fn, order_id):
    try:
        return fn(Commerce(engine(), identity()), order_id)
    except BusinessError as exc:
        return {"error": str(exc)}


def get_order_status(order_id: int) -> dict:
    return _read(Commerce.order, order_id)


def get_order_details(order_id: int) -> dict:
    return _read(lambda svc, oid: svc.order(oid, details=True), order_id)


def track_shipment(order_id: int) -> dict:
    result = get_order_status(order_id)
    if "error" not in result:
        result["tracking_message"] = {
            "placed": "Order placed, not yet shipped.",
            "shipped": "In transit.",
            "delivered": "Delivered.",
            "cancelled": "Order was cancelled; no shipment in progress.",
        }[result["status"]]
    return result


def check_refund_eligibility(order_id: int) -> dict:
    try:
        amount = eligibility(engine(), identity(), order_id)
        return dict(
            order_id=order_id,
            eligible=True,
            reason="Order is delivered and has refundable balance.",
            available=str(amount),
        )
    except (ResourceNotFoundError, DatabaseOperationError) as exc:
        return {"error": str(exc)}
    except BusinessError as exc:
        return dict(order_id=order_id, eligible=False, reason=str(exc))


def initiate_refund(order_id: int, reason: str, *, idempotency_key: str | None = None) -> dict:
    try:
        cmd = RefundRequest(order_id=order_id, reason=reason)
        key = uuid4().hex if idempotency_key is None else idempotency_key
        principal = identity()
        if principal.user_id:
            raise BusinessError("Use the approval workflow.")
        return request_refund(engine(), principal, cmd, key).model_dump(mode="json")
    except ValidationError:
        return {"error": "Invalid refund request."}
    except (ResourceNotFoundError, DatabaseOperationError) as exc:
        return {"error": str(exc)}
    except BusinessError as exc:
        return dict(order_id=order_id, success=False, reason=str(exc))


def get_payment_status(order_id: int) -> dict:
    return _read(Commerce.payment, order_id)


def process_payment(order_id: int, method: str) -> dict:
    try:
        return Commerce(engine(), identity()).pay(order_id, method)
    except (ResourceNotFoundError, DatabaseOperationError) as exc:
        return {"error": str(exc)}
    except BusinessError as exc:
        return dict(order_id=order_id, success=False, reason=str(exc))


_FAQ = {
    "shipping": "Standard shipping takes 3-5 business days. Expedited shipping (1-2 days) is available at checkout.",
    "return": "Items can be returned within 30 days of delivery for a full refund, provided they are unused and in original packaging.",
    "cancel": "Orders can be cancelled free of charge before they ship. Once shipped, they must be returned instead.",
    "refund": "Refunds are issued to the original payment method within 5-7 business days of approval.",
    "contact": "You can reach human support at support@example.com, Mon-Fri 9am-6pm.",
}


def answer_faq(question: str) -> str:
    """Answer a general policy question (shipping, returns, cancellations, refunds, contact info)."""
    q = question.lower()
    for keyword, answer in _FAQ.items():
        if keyword in q:
            return answer
    return (
        "I don't have a specific policy answer for that. "
        "You can reach human support at support@example.com for more detail."
    )


def escalate_to_human(reason: str, context: str) -> dict:
    ticket_id = uuid4().hex[:8]
    logger.warning("simulated_escalation")
    return dict(
        escalated=True,
        ticket_id=ticket_id,
        message=f"Human assistance is needed. Demo reference #{ticket_id}.",
    )
