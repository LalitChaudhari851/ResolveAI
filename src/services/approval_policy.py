"""Authenticated principals and the versioned, deterministic USD policy."""

import os
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from typing import Literal

from src.core.exceptions import BusinessError, ResourceNotFoundError


class Forbidden(BusinessError):
    status = 403
    message = "This action is not permitted."


class ReviewRequired(BusinessError):
    message = "Policy or evidence needs investigation. No refund was executed."


@dataclass(frozen=True)
class Actor:
    tenant_id: int
    role: Literal["customer", "support", "manager", "administrator"]
    customer_id: int | None = None
    user_id: str | None = None
    session_id: str | None = None

    @classmethod
    def customer(cls, owner):
        return cls(owner.tenant_id, "customer", owner.customer_id, owner.user_id, owner.session_id)

    @property
    def identifier(self):
        if self.user_id:
            return "user:" + self.user_id
        return f"{self.role}:{self.tenant_id}:{self.customer_id or 'demo'}"

    def scope(self):
        if self.role == "customer" and self.customer_id:
            return {"tenant_id": self.tenant_id, "customer_id": self.customer_id}
        if self.role in {"support", "manager"} and self.customer_id is None:
            return {"tenant_id": self.tenant_id}
        raise Forbidden()


def demo_enabled():
    return os.getenv("RESOLVE_OFFLINE_FIXTURES") == "1" and os.getenv("RESOLVE_ENV") in {
        "test",
        "evaluation",
    }


@dataclass(frozen=True)
class Policy:
    automatic: Decimal
    support: Decimal
    seconds: int
    include_pending: bool = True

    @classmethod
    def load(cls):
        try:
            low = Decimal(os.getenv("RESOLVE_CONFIRM_BELOW", "25"))
            high = Decimal(os.getenv("RESOLVE_SUPPORT_THROUGH", "100"))
            ttl = int(os.getenv("RESOLVE_APPROVAL_SECONDS", "86400"))
            if not (
                low.is_finite()
                and high.is_finite()
                and 0 < low < high <= 999999999999
                and 1 <= ttl <= 2592000
                and low == low.quantize(Decimal(".01"))
                and high == high.quantize(Decimal(".01"))
            ):
                raise ReviewRequired()
            scope = os.getenv("RESOLVE_CUMULATIVE_POLICY", "outstanding")
            if scope not in {"outstanding", "confirmed"}:
                raise ReviewRequired()
            return cls(low, high, ttl, scope == "outstanding")
        except (InvalidOperation, ValueError, OverflowError):
            raise ReviewRequired() from None

    @property
    def version(self):
        return sha256(
            f"usd-v2:{self.include_pending}:{self.automatic:.2f}:{self.support:.2f}:{self.seconds}".encode()
        ).hexdigest()

    def classify(self, amount, currency, suspicious=False):
        if currency != "USD" or amount <= 0:
            raise ReviewRequired()
        if suspicious:
            return "investigate", "flagged"
        if amount < self.automatic:
            return "customer", "low"
        if amount <= self.support:
            return "support", "standard"
        return "manager", "high"


def authorize(a, actor, action):
    from src.services.security import require

    permission = {
        "approve": "refund.high" if a.level == "manager" else "refund.standard",
        "reject": "refund.reject",
        "cancel": "refund.cancel",
        "confirm": "refund.confirm",
    }.get(action)
    require(actor, permission)
    if any(getattr(a, k) != v for k, v in actor.scope().items()):
        raise ResourceNotFoundError()
    if action == "cancel" and actor.role == "customer":
        return
    if (
        action == "confirm"
        and actor.role == "customer"
        and a.level == "customer"
        and actor.identifier == a.requester
    ):
        return
    if actor.role in {"support", "manager"} and actor.identifier != a.requester:
        if action == "reject" and (actor.role == "manager" or a.level == "support"):
            return
        if action == "approve" and (
            a.level == "support" or (a.level == "manager" and actor.role == "manager")
        ):
            return
    raise Forbidden()
