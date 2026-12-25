import secrets

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import select
from sqlalchemy.orm import Session

from src.backend import bootstrap
from src.database.models import (
    ApprovalRequest,
    Conversation,
    Customer,
    Membership,
    Order,
    OrderItem,
    Payment,
    Snapshot,
    SupportTicket,
    Tenant,
    User,
    UTCDateTime,
    Workflow,
    now,
)
from tests.conftest import migrate


def test_phase_four_pending_preserved_without_accounts(database, owner):
    from datetime import date, timedelta
    from decimal import Decimal
    from hashlib import sha256

    import sqlalchemy as sa

    cfg = Config("alembic.ini")
    with database.begin() as c:
        cfg.attributes["connection"] = c
        command.upgrade(cfg, "0003")
    ts = now()
    aid = "a" * 32
    wid = "b" * 32
    cid = "c" * 32
    cpid = "d" * 32
    fp = sha256(b"pending-order-1001").hexdigest()
    with Session(database) as s, s.begin():
        s.add(Tenant(tenant_id=1, name="Demo store 1"))
        s.flush()
        s.add(Customer(tenant_id=1, customer_id=1, name="Demo customer 1"))
        s.flush()
        s.add(
            Order(
                tenant_id=1,
                customer_id=1,
                order_id=1001,
                recipient="Alice Chen",
                status="delivered",
                order_date=date(2026, 6, 1),
                amount=Decimal("79.99"),
                currency="USD",
            )
        )
        s.add(
            OrderItem(
                tenant_id=1,
                customer_id=1,
                order_id=1001,
                name="Wireless Headphones",
                quantity=1,
                unit_price=Decimal("79.99"),
            )
        )
        p = Payment(
            tenant_id=1,
            customer_id=1,
            order_id=1001,
            reference="mock-pay-1001",
            method="card",
            status="paid",
            amount=Decimal("79.99"),
            currency="USD",
            refunded=Decimal("0.00"),
        )
        s.add(p)
        s.flush()
        s.add(Conversation(id=cid, session_id="s-legacy", tenant_id=1, customer_id=1, pending=[]))
        s.flush()
        s.add(
            Workflow(
                id=wid,
                conversation_id=cid,
                tenant_id=1,
                customer_id=1,
                request_id="req-legacy",
                fingerprint=fp,
                status="waiting",
                deadline=ts + timedelta(hours=1),
                lease_until=ts + timedelta(hours=1),
                settings={"mode": "multi"},
                counters={},
            )
        )
        s.flush()
        s.add(
            Snapshot(
                id=cpid,
                tenant_id=1,
                customer_id=1,
                workflow_id=wid,
                encoding="json",
                payload=b"{}",
                info={},
            )
        )
        s.flush()
        s.add(
            ApprovalRequest(
                id=aid,
                tenant_id=1,
                customer_id=1,
                workflow_id=wid,
                conversation_id=cid,
                checkpoint_id=cpid,
                operation="refund",
                order_id=1001,
                payment_id=p.payment_id,
                payment_amount=Decimal("79.99"),
                balance=Decimal("79.99"),
                amount=Decimal("79.99"),
                currency="USD",
                reason="Damaged item",
                risk="standard",
                level="support",
                policy="default",
                requester="customer",
                status="PENDING",
                version=1,
                expires_at=ts + timedelta(days=1),
                key="legacy-key-1001",
                fingerprint=fp,
            )
        )
    # Seed a pre-0005 ticket row without the new columns so 0003 -> head covers it.
    with database.begin() as c:
        c.execute(
            sa.table(
                "support_tickets",
                sa.column("ticket_id"),
                sa.column("tenant_id"),
                sa.column("customer_id"),
                sa.column("order_id"),
                sa.column("subject"),
                sa.column("status"),
                sa.column("details", sa.JSON),
                sa.column("created_at", UTCDateTime()),
                sa.column("updated_at", UTCDateTime()),
            ).insert(),
            {
                "ticket_id": 1,
                "tenant_id": 1,
                "customer_id": 1,
                "order_id": 1001,
                "subject": "Pre-0005 ticket",
                "status": "open",
                "details": {"priority": "high"},
                "created_at": ts,
                "updated_at": ts,
            },
        )
    migrate(database)
    migrate(database, "check")
    with Session(database) as s:
        assert not s.scalar(select(User)) and not s.scalar(select(Membership))
        a = s.get(ApprovalRequest, aid)
        assert a.status == "PENDING" and s.get(Snapshot, a.checkpoint_id)
        t = s.get(SupportTicket, 1)
        assert t.priority == "high" and t.sla_due_at is not None


def test_local_bootstrap_gated_atomic_and_repeatable(db, monkeypatch):
    monkeypatch.setattr(bootstrap, "default_engine", lambda: db)
    monkeypatch.setattr(
        bootstrap.sys, "stdin", type("Terminal", (), {"isatty": lambda self: True})()
    )
    monkeypatch.setenv("RESOLVE_ALLOW_BOOTSTRAP", "1")
    monkeypatch.setenv("RESOLVE_ENV", "production")
    with pytest.raises(SystemExit):
        bootstrap.main()
    monkeypatch.setenv("RESOLVE_ENV", "local")
    monkeypatch.delenv("RESOLVE_ALLOW_BOOTSTRAP")
    with pytest.raises(SystemExit):
        bootstrap.main()
    monkeypatch.setenv("RESOLVE_ALLOW_BOOTSTRAP", "1")
    same = secrets.token_urlsafe(25)
    monkeypatch.setattr(bootstrap, "getpass", lambda _: same)
    with pytest.raises(SystemExit):
        bootstrap.main()
    with Session(db) as s:
        assert not s.scalar(select(User))
    passwords = iter([v for _ in range(4) for v in [secrets.token_urlsafe(25)] * 2])

    def prompt(_):
        # A second connection must be able to sign in during a setup prompt.
        if db.dialect.name == "sqlite":
            with db.connect() as other:
                other.exec_driver_sql("PRAGMA busy_timeout=100")
                other.exec_driver_sql("BEGIN IMMEDIATE")
                other.rollback()
        return next(passwords)

    monkeypatch.setattr(bootstrap, "getpass", prompt)
    bootstrap.main()
    bootstrap.main()
    with Session(db) as s:
        assert sorted(s.scalars(select(Membership.role))) == [
            "administrator",
            "customer",
            "manager",
            "support",
        ]
