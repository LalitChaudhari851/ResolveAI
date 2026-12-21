from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from threading import Barrier

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from src.core.exceptions import DuplicateRefundError, InsufficientRefundBalanceError
from src.database.models import AuditEvent, IdempotencyRecord, Payment, Refund
from src.schemas.refund import RefundRequest
from src.services.refund_service import simulate_refund

pytestmark = pytest.mark.concurrency


@pytest.mark.parametrize("mode", ["identical", "different", "partial"])
def test_competing_requests(db, owner, mode):
    n = 100 if mode != "partial" else 8
    start = Barrier(n, timeout=90)
    amount = "45.00" if mode == "partial" else None
    command = RefundRequest(order_id=1001, reason="broken", amount=amount)

    def attempt(i):
        start.wait()
        try:
            return simulate_refund(
                db, owner, command, "shared" if mode == "identical" else f"request-{i}"
            )
        except (DuplicateRefundError, InsufficientRefundBalanceError):
            return None

    with ThreadPoolExecutor(n) as pool:
        results = list(pool.map(attempt, range(n)))
    successes = [x for x in results if x]
    assert len(successes) == (n if mode == "identical" else 1)
    assert len({r.refund_id for r in successes}) == 1
    with Session(db) as session:
        payment = session.scalar(select(Payment).filter_by(**owner.model_dump(), order_id=1001))
        rows = session.scalars(select(Refund).filter_by(payment_id=payment.payment_id)).all()
        assert len(rows) == 1
        assert rows[0].amount == payment.refunded == Decimal(amount or "79.99")
        assert payment.status == ("partially_refunded" if amount else "refunded")
        assert session.scalar(select(func.count()).select_from(AuditEvent)) == 1
        assert session.scalar(select(func.count()).select_from(IdempotencyRecord)) == 1
        assert session.scalar(select(AuditEvent)).reference == rows[0].reference
