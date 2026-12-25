"""Explicit, deterministic local fixture loader. Never reset existing business rows."""

import argparse
import random
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from src.core.config import default_sla_due
from src.database.engine import get_engine
from src.database.models import (
    Customer,
    Order,
    OrderItem,
    Payment,
    Refund,
    SupportTicket,
    Tenant,
    now,
)

DEMO = [
    ("Alice Chen", "Wireless Headphones", "delivered", "79.99", "paid", "2026-06-01"),
    ("Ben Torres", "Mechanical Keyboard", "shipped", "129.00", "paid", "2026-06-20"),
    ("Carla Diaz", "USB-C Hub", "placed", "34.50", "pending", "2026-06-28"),
    ("Dev Patel", "Standing Desk", "delivered", "349.00", "paid", "2026-05-15"),
    ("Elena Novak", "Desk Lamp", "cancelled", "24.99", "refunded", "2026-06-10"),
    ("Farid Haidari", "Bluetooth Speaker", "delivered", "59.99", "paid", "2026-06-05"),
    ("Grace Kim", "Laptop Stand", "shipped", "42.00", "paid", "2026-06-25"),
    ("Hassan Ali", "Webcam", "placed", "55.00", "pending", "2026-06-29"),
    ("Ines Moreau", "Ergonomic Mouse", "delivered", "29.99", "paid", "2026-06-12"),
    ("Jonas Weber", "Noise-Cancelling Earbuds", "shipped", "149.00", "paid", "2026-06-27"),
]


def seed(session: Session, *, tenants=3, customers=100, orders=500, random_seed=42):
    if not 1 <= tenants <= customers or orders < 0:
        raise ValueError(
            "Require positive tenants, at least one customer per tenant and nonnegative orders"
        )
    # An empty target is the only safe automatic import. A repeat is a no-op.
    if session.scalar(select(Tenant.tenant_id).limit(1)) is not None:
        return False
    rng = random.Random(random_seed)
    session.add_all(Tenant(tenant_id=i, name=f"Demo store {i}") for i in range(1, tenants + 1))
    session.flush()
    owners = [
        dict(tenant_id=i % tenants + 1, customer_id=i // tenants + 1) for i in range(customers)
    ]
    session.add_all(
        Customer(**owner, name=f"Demo customer {i + 1}") for i, owner in enumerate(owners)
    )
    session.flush()
    lines, payments, claims, tickets = [], [], [], []
    for i in range(orders):
        order_id = 1001 + i
        if i < len(DEMO):
            owner = owners[0]
            recipient, item, state, price, paid, day = DEMO[i]
            amount = Decimal(price)
            placed = date.fromisoformat(day)
        else:
            owner = owners[(i - 9) % customers]
            recipient = f"Recipient {i}"
            item = rng.choice(DEMO)[1]
            amount = Decimal(rng.randint(1500, 80000)).scaleb(-2)
            placed = date(2026, 6, 30) - timedelta(days=rng.randrange(100))
            state, paid = (
                ("delivered", "partially_refunded"),
                ("placed", "failed"),
                ("delivered", "paid"),
                ("shipped", "paid"),
                ("cancelled", "refunded"),
                ("placed", "pending"),
                ("delivered", "paid"),
                ("delivered", "paid"),
            )[(i - 10) % 8]
        ids = dict(**owner, order_id=order_id)
        session.add(
            Order(
                **ids,
                recipient=recipient,
                status=state,
                order_date=placed,
                amount=amount,
                currency="USD",
            )
        )
        lines.append(OrderItem(**ids, name=item, quantity=1, unit_price=amount))
        refunded = amount if paid == "refunded" else Decimal("0.00")
        if paid == "partially_refunded":
            refunded = Decimal("5.00")
        payment = Payment(
            **ids,
            reference=f"mock-pay-{order_id}",
            method="paypal" if i in (3, 6) else "card",
            status=paid,
            amount=amount,
            currency="USD",
            refunded=refunded,
        )
        payments.append(payment)
        status = None
        if refunded:
            status = "completed"
        elif i == 3:
            status = "requested"
        elif i >= 10 and (i - 10) % 8 == 2:
            status = "rejected"
        if status:
            reason = (
                "Order cancelled before shipping"
                if state == "cancelled"
                else "Item arrived damaged"
            )
            claims.append(
                (
                    payment,
                    Refund(
                        **ids,
                        reference=f"mock-ref-{order_id}",
                        amount=refunded or amount,
                        payment_amount=amount,
                        currency="USD",
                        status=status,
                        reason=reason,
                    ),
                )
            )
            ticket_status = "open" if status == "requested" else "closed"
            created = now()
            tickets.append(
                SupportTicket(
                    **ids,
                    subject=reason,
                    status=ticket_status,
                    priority="normal",
                    sla_due_at=default_sla_due("normal", created) if ticket_status == "open" else None,
                    created_at=created,
                    updated_at=created,
                )
            )
        elif paid == "failed":
            created = now()
            tickets.append(
                SupportTicket(
                    **ids,
                    subject="Payment failed",
                    status="open",
                    priority="high",
                    sla_due_at=default_sla_due("high", created),
                    created_at=created,
                    updated_at=created,
                )
            )
    session.flush()
    session.add_all(lines + payments + tickets)
    session.flush()
    for payment, claim in claims:
        claim.payment_id = payment.payment_id
        session.add(claim)
    session.commit()
    return True


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for name, default in [("tenants", 3), ("customers", 100), ("orders", 500), ("random-seed", 42)]:
        parser.add_argument(f"--{name}", type=int, default=default)
    engine = get_engine()
    try:
        with Session(engine) as db:
            print(
                "Synthetic data created."
                if seed(db, **vars(parser.parse_args()))
                else "Nonempty database left unchanged."
            )
    except Exception:
        raise SystemExit(
            "Seeding failed. Check local database configuration and migration state."
        ) from None
    finally:
        engine.dispose()
