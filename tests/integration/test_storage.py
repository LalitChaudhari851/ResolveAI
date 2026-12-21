from decimal import Decimal

import pytest
from sqlalchemy import event, func, inspect, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from src.backend.seed import seed
from src.core.config import Identity
from src.core.exceptions import (
    DatabaseOperationError,
    DuplicateRefundError,
    IdempotencyConflictError,
    InsufficientRefundBalanceError,
    InvalidPaymentStateError,
    InvalidRequestError,
    RefundNotEligibleError,
    ResourceNotFoundError,
)
from src.database.models import (
    AuditEvent,
    Base,
    Customer,
    IdempotencyRecord,
    Order,
    Payment,
    Refund,
    SupportTicket,
    Tenant,
)
from src.database.repositories import Repository
from src.schemas.refund import RefundRequest
from src.services.commerce import Commerce
from src.services.refund_service import eligibility, request_refund, simulate_refund
from tests.conftest import migrate


def cmd(order=1001, amount=None, currency=None):
    return RefundRequest(order_id=order, reason="damaged", amount=amount, currency=currency)


def count(s, model):
    return s.scalar(select(func.count()).select_from(model))


def test_migration_round_trip(database):
    migrate(database)
    migrate(database, "check")
    assert set(inspect(database).get_table_names()) == set(Base.metadata.tables) | {
        "alembic_version"
    }
    migrate(database, "downgrade")
    assert set(inspect(database).get_table_names()) == {"alembic_version"}
    migrate(database)


def test_default_seed_and_repeat_preserve_changes(database, owner):
    migrate(database)
    with Session(database) as s:
        assert seed(s)
        assert [count(s, t) for t in (Tenant, Customer, Order, Payment)] == [3, 100, 500, 500]
        assert count(s, SupportTicket) > 0
        assert {"requested", "completed", "rejected"} == set(s.scalars(select(Refund.status)))
        assert {"partially_refunded", "failed", "pending", "paid", "refunded"} == set(
            s.scalars(select(Payment.status))
        )
        assert s.get(Order, (1, 1001)).created_at.utcoffset().total_seconds() == 0
    Commerce(database, owner).pay(1003, "paypal")
    with Session(database) as s:
        assert not seed(s)
        assert Repository(s, owner).payment(1003).status == "paid"


def test_partial_exhaustion_and_overdraft(db, owner):
    simulate_refund(db, owner, cmd(amount="0.01"), "p1")
    assert eligibility(db, owner, 1001) == Decimal("79.98")
    with pytest.raises(InsufficientRefundBalanceError):
        simulate_refund(db, owner, cmd(amount="79.99"), "p2")
    result = simulate_refund(db, owner, cmd(), "remainder")
    assert result.amount == Decimal("79.98")
    with pytest.raises(DuplicateRefundError):
        simulate_refund(db, owner, cmd(), "p3")
    with Session(db) as s:
        payment = Repository(s, owner).payment(1001)
        assert payment.status == "refunded" and payment.refunded == payment.amount
        assert count(s, AuditEvent) == count(s, IdempotencyRecord) == 2


def test_replay_after_new_connection_and_conflicting_key(db, owner):
    first = simulate_refund(db, owner, cmd(amount="10.0"), "retry")
    db.dispose()
    for _ in range(3):
        assert simulate_refund(db, owner, cmd(amount="10.00"), "retry") == first
    with pytest.raises(IdempotencyConflictError):
        simulate_refund(db, owner, cmd(1006), "retry")
    with Session(db) as s:
        assert len(Repository(s, owner).refunds(1001)) == count(s, AuditEvent) == 1


def test_pending_request_blocks_any_settlement(db, owner):
    result = request_refund(db, owner, cmd(), "hold")
    assert request_refund(db, owner, cmd(), "hold") == result
    with pytest.raises(DuplicateRefundError):
        simulate_refund(db, owner, cmd(), "hold")
    with Session(db) as s:
        assert Repository(s, owner).payment(1001).refunded == 0
        assert count(s, AuditEvent) == 1


def test_rollback_at_audit_flush_and_retry(db, owner):
    def fail(conn, cursor, stmt, *args):
        if stmt.lower().startswith("insert into audit_events"):
            raise IntegrityError("fault", {}, Exception("injected"))

    event.listen(db, "before_cursor_execute", fail)
    try:
        with pytest.raises(DatabaseOperationError):
            simulate_refund(db, owner, cmd(), "retry")
    finally:
        event.remove(db, "before_cursor_execute", fail)
    with Session(db) as s:
        repo = Repository(s, owner)
        assert not repo.refunds(1001)
        assert repo.payment(1001).refunded == 0
        assert count(s, AuditEvent) == count(s, IdempotencyRecord) == 0
    assert simulate_refund(db, owner, cmd(), "retry").status == "completed"


@pytest.mark.parametrize("tenant,customer", [(1, 2), (2, 1)])
def test_invisible_to_other_owners_and_tenants(db, tenant, customer):
    identity = Identity(tenant_id=tenant, customer_id=customer)
    svc = Commerce(db, identity)
    for fn in [
        lambda: svc.order(1001),
        lambda: svc.payment(1001),
        lambda: svc.pay(1003, "card"),
        lambda: simulate_refund(db, identity, cmd(), "k"),
        lambda: request_refund(db, identity, cmd(), "k"),
    ]:
        with pytest.raises(ResourceNotFoundError):
            fn()
    with Session(db) as s:
        assert not Repository(s, identity).refunds(1004)
        assert count(s, IdempotencyRecord) == count(s, AuditEvent) == 0


def test_same_reference_and_key_distinct_tenants(db, owner):
    other = Identity(tenant_id=2, customer_id=1)
    with Session(db) as s, s.begin():
        order = s.get(Order, (1, 1001))
        s.add(
            Order(
                **other.model_dump(),
                order_id=1001,
                order_date=order.order_date,
                status="delivered",
                recipient="Second",
                currency="INR",
                amount=Decimal("100"),
            )
        )
        s.flush()
        s.add(
            Payment(
                **other.model_dump(),
                order_id=1001,
                status="paid",
                method="card",
                amount=Decimal("100"),
                currency="INR",
                reference="other",
            )
        )
    assert simulate_refund(db, owner, cmd(), "k").currency == "USD"
    assert simulate_refund(db, other, cmd(), "k").currency == "INR"


def test_payment_transition_guard(db, owner):
    with Session(db) as s, s.begin():
        Repository(s, owner).payment(1003).status = "failed"
    with pytest.raises(InvalidPaymentStateError):
        Commerce(db, owner).pay(1003, "card")
    with pytest.raises(InvalidRequestError):
        Commerce(db, owner).pay(1008, "bank-account")


def test_business_rejections_leave_no_records(db, owner):
    with pytest.raises(InvalidRequestError):
        simulate_refund(db, owner, cmd(currency="EUR"), "bad")
    with pytest.raises(RefundNotEligibleError):
        simulate_refund(db, owner, cmd(1002), "shipped")
    with Session(db) as s, s.begin():
        Repository(s, owner).payment(1001).status = "pending"
    with pytest.raises(InvalidPaymentStateError):
        simulate_refund(db, owner, cmd(), "pending")
    with Session(db) as s:
        assert count(s, IdempotencyRecord) == 0


def test_direct_invalid_refund_links_and_amounts(db, owner):
    with Session(db) as s:
        p = Repository(s, owner).payment(1001)
        valid = dict(
            tenant_id=1,
            customer_id=1,
            order_id=1001,
            payment_id=p.payment_id,
            reference="bad",
            amount=p.amount,
            payment_amount=p.amount,
            currency="USD",
            reason="broken",
            status="completed",
        )
    for invalid in [
        dict(amount=Decimal("-1")),
        dict(amount=Decimal("80")),
        dict(currency="EUR"),
        dict(customer_id=2),
        dict(tenant_id=2),
        dict(order_id=1006),
        dict(payment_amount=Decimal("90")),
    ]:
        with pytest.raises(IntegrityError), Session(db) as s, s.begin():
            s.add(Refund(**(valid | invalid)))
    with Session(db) as s, s.begin():
        s.add(Refund(**valid))
    with pytest.raises(IntegrityError), Session(db) as s, s.begin():
        s.add(Refund(**(valid | dict(reference="duplicate"))))


def test_direct_invalid_order_and_payment(db, owner):
    with pytest.raises(IntegrityError), Session(db) as s, s.begin():
        s.get(Order, (1, 1001)).amount = Decimal("-0.01")
    with pytest.raises(IntegrityError), Session(db) as s, s.begin():
        Repository(s, owner).payment(1001).refunded = Decimal("99")
    with pytest.raises(IntegrityError), Session(db) as s, s.begin():
        Repository(s, owner).payment(1001).customer_id = 2
