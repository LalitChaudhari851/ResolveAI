"""Owned synthetic requests and private ticket evidence."""

import base64
import json
from hashlib import sha256
from io import BytesIO
from typing import Annotated, Literal

from fastapi import APIRouter, Header, Response
from PIL import Image, UnidentifiedImageError
from pydantic import Field, SecretStr
from sqlalchemy import select

from src.auth_api import Database, Input, Principal
from src.core.config import default_sla_due
from src.core.exceptions import (
    BusinessError,
    IdempotencyConflictError,
    InvalidRequestError,
    ResourceNotFoundError,
)
from src.database.engine import transaction
from src.database.models import IdempotencyRecord, SupportTicket, TicketMessage, TicketPhoto, now
from src.database.repositories import Repository
from src.services import security
from src.services.chat import safe_text
from src.services.commerce import cancellation_eligible

router = APIRouter(prefix="/v1", tags=["Customer requests"])


class TicketRequest(Input):
    kind: Literal["support", "return", "replacement"] = "support"
    order_id: int | None = Field(default=None, gt=0, le=2147483647)
    subject: str = Field(min_length=1, max_length=120)
    body: str = Field(min_length=1, max_length=4000)
    photo: SecretStr | None = None


def photo_bytes(raw: str):
    """Decode pixels and discard metadata, filenames and any trailing original bytes."""
    try:
        data = base64.b64decode(raw, validate=True)
        if len(data) > 2097152:
            raise ValueError()
        with Image.open(BytesIO(data), formats=["JPEG", "PNG"]) as image:
            if image.width * image.height > 12000000 or getattr(image, "is_animated", False):
                raise ValueError()
            image.load()
            image.thumbnail((1600, 1600))
            rgb = image.convert("RGB")
            rgb.info.clear()
            output = BytesIO()
            rgb.save(output, format="JPEG", quality=85)
            return output.getvalue()
    except (
        ValueError,
        OSError,
        UnidentifiedImageError,
        Image.DecompressionBombError,
        SyntaxError,
        OverflowError,
    ) as exc:
        raise InvalidRequestError("Use a valid JPEG or PNG up to 2 MiB and 12 megapixels.") from exc


@router.post("/tickets", status_code=201)
def open_ticket(
    body: TicketRequest,
    db: Database,
    actor: Principal,
    idempotency_key: Annotated[str, Header(min_length=1, max_length=128)],
):
    security.require(actor, "orders")
    subject = safe_text(body.subject.strip())
    message = safe_text(body.body.strip())
    claim = body.kind != "support"
    if not subject or not message or (claim and (not body.order_id or not body.photo)):
        raise InvalidRequestError(
            "Provide a subject, details, and a damage photo for returns or replacements."
        )
    raw = body.photo.get_secret_value() if body.photo else ""
    photo = photo_bytes(raw) if body.photo else None
    fingerprint = sha256(
        json.dumps([body.kind, body.order_id, subject, message, raw]).encode()
    ).hexdigest()
    owner = actor.scope()
    key = dict(**owner, operation="ticket.open", key=idempotency_key)
    with transaction(db, write=True) as s:
        security.check_actor(s, actor, "orders", True)
        previous = s.get(IdempotencyRecord, key)
        if previous:
            if previous.fingerprint != fingerprint or not previous.response:
                raise IdempotencyConflictError()
            return json.loads(previous.response)
        if body.order_id:
            order = Repository(s, security.customer_identity(actor)).order(body.order_id, lock=True)
            if claim and order.status != "delivered":
                raise BusinessError(
                    "Only delivered orders can be submitted for return or replacement."
                )
        t = SupportTicket(
            **owner,
            order_id=body.order_id,
            subject=subject[:120],
            status="open",
            priority="normal",
            sla_due_at=default_sla_due("normal", now()),
            details={"kind": body.kind, "next_action": "Support review"},
        )
        s.add(t)
        s.flush()
        s.add(
            TicketMessage(
                **owner,
                ticket_id=t.ticket_id,
                author_id=actor.user_id,
                author_role="customer",
                visibility="public",
                body=message[:4000],
            )
        )
        if photo:
            s.add(TicketPhoto(**owner, ticket_id=t.ticket_id, content=photo))
        security.audit(
            s,
            "ticket.opened",
            actor.tenant_id,
            actor.user_id,
            "ticket",
            str(t.ticket_id),
            reason=body.kind,
        )
        result = dict(ticket_id=t.ticket_id, kind=body.kind)
        s.add(IdempotencyRecord(**key, fingerprint=fingerprint, response=json.dumps(result)))
        return result


@router.get("/tickets/{ticket_id}/photo")
def photo(ticket_id: int, actor: Principal, db: Database):
    security.require(actor, "tickets.read")
    with transaction(db) as s:
        data = s.scalar(select(TicketPhoto.content).filter_by(**actor.scope(), ticket_id=ticket_id))
        if not data:
            raise ResourceNotFoundError()
        return Response(
            data,
            media_type="image/jpeg",
            headers={
                "Content-Disposition": "attachment; filename=damage.jpg",
                "Cache-Control": "private, no-store",
                "X-Content-Type-Options": "nosniff",
            },
        )


@router.post("/orders/{order_id}/cancel")
def cancel(order_id: int, actor: Principal, db: Database):
    with transaction(db, write=True) as s:
        security.check_actor(s, actor, "orders", True)
        repo = Repository(s, security.customer_identity(actor))
        order = repo.order(order_id, lock=True)
        payment = repo.payment(order_id, lock=True)
        if payment.status not in {"pending", "failed"}:
            if order.status in {"placed", "shipped"}:
                raise BusinessError("Payment captured. Contact support for help before delivery.")
            raise BusinessError("Payment captured. Use the refund request flow.")
        if cancellation_eligible(order.status, payment.status):
            order.status = "cancelled"
            security.audit(
                s, "order.cancelled", actor.tenant_id, actor.user_id, "order", str(order_id)
            )
        elif order.status != "cancelled":
            raise BusinessError("Only unshipped orders may be cancelled.")
        return {"order_id": order_id, "status": order.status}
