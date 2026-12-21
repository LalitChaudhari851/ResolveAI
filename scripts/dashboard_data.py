"""Optional fictional ticket history for the isolated dashboard only."""

import random
from datetime import timedelta
from hashlib import sha256
from pathlib import Path

from sqlalchemy import select

from src.core.config import ROOT
from src.database.engine import transaction
from src.database.models import Customer, SupportTicket, now


def populate(engine):
    if engine.dialect.name != "sqlite" or not Path(engine.url.database).resolve().is_relative_to(
        ROOT / ".local"
    ):
        raise ValueError("Require a project-local disposable store")
    topics = [
        "Change delivery address",
        "Replacement request",
        "Package inspection",
        "Warranty evidence",
        "Missing parcel",
        "Checkout issue",
        "Return packaging",
        "Unexpected charge",
        "International shipping",
        "Delivery instructions",
    ]
    rng = random.Random(19)
    with transaction(engine, write=True) as session:
        customer = session.get(Customer, (1, 2))
        if not customer or customer.name != "Demo customer 4":
            raise ValueError("Expected synthetic dashboard fixture")
        for i in range(54):
            ref = sha256(f"resolveai-dashboard-ticket-{i}".encode()).hexdigest()[:32]
            if session.scalar(select(SupportTicket.ticket_id).filter_by(workflow_ref=ref)):
                continue
            at = now() - timedelta(days=rng.randint(1, 28), minutes=rng.randint(0, 1000))
            session.add(
                SupportTicket(
                    tenant_id=1,
                    customer_id=2,
                    workflow_ref=ref,
                    subject=rng.choice(topics),
                    status="open" if i % 7 == 0 else "closed",
                    details={"priority": "high" if i % 5 == 0 else "normal"},
                    created_at=at,
                    updated_at=at,
                )
            )


if __name__ == "__main__":
    from src.database.engine import default_engine

    engine = default_engine()
    if Path(engine.url.database).resolve() != ROOT / ".local" / "dashboard.db":
        raise SystemExit("Use the isolated dashboard setup script")
    populate(engine)
