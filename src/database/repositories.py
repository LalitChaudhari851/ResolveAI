"""All application lookups require server-provided tenant and customer scope."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from src.core.config import Identity
from src.core.exceptions import OwnershipError, ResourceNotFoundError
from src.database.models import Order, OrderItem, Payment, Refund, SupportTicket


class Repository:
    def __init__(self, db: Session, identity: Identity):
        if not isinstance(identity, Identity):
            raise OwnershipError()
        self.db = db
        self.owner = identity.model_dump()

    def _one(self, model, order_id, lock):
        stmt = select(model).filter_by(**self.owner, order_id=order_id)
        item = self.db.scalar(stmt.with_for_update() if lock else stmt)
        if item is None:
            raise ResourceNotFoundError()
        return item

    def order(self, order_id: int, *, lock=False) -> Order:
        return self._one(Order, order_id, lock)

    def payment(self, order_id: int, *, lock=False) -> Payment:
        return self._one(Payment, order_id, lock)

    def items(self, order_id: int):
        return self.db.scalars(
            select(OrderItem).filter_by(**self.owner, order_id=order_id).order_by(OrderItem.item_id)
        ).all()

    def refunds(self, order_id: int):
        return self.db.scalars(
            select(Refund).filter_by(**self.owner, order_id=order_id).order_by(Refund.refund_id)
        ).all()

    def tickets(self, offset=0, limit=50):
        return self.db.scalars(
            select(SupportTicket)
            .filter_by(**self.owner)
            .order_by(SupportTicket.ticket_id.desc())
            .offset(offset)
            .limit(limit)
        ).all()
