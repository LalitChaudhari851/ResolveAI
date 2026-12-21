"""Read-only legacy snapshot validation. Import only to an empty migrated staging DB."""

import argparse
import json
import sqlite3
from collections import Counter
from contextlib import closing
from datetime import date
from decimal import Decimal
from pathlib import Path

from pydantic import BaseModel, ConfigDict, PositiveInt
from sqlalchemy import select
from sqlalchemy.orm import Session

from src.database.engine import get_engine
from src.database.models import Customer, Order, OrderItem, Payment, Refund, Tenant


class Mapping(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tenant_id: PositiveInt
    customer_id: PositiveInt
    currency: str


def read_snapshot(path: Path, mapping: dict):
    with closing(sqlite3.connect(path.resolve(strict=True).as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN")
        orders = db.execute("SELECT * FROM orders ORDER BY order_id").fetchall()
        payments = db.execute("SELECT * FROM payments").fetchall()
        refunds = db.execute("SELECT * FROM refunds").fetchall()
    ids = {o["order_id"] for o in orders}
    if not ids or set(mapping) != {str(i) for i in ids}:
        raise ValueError("Supply a reviewed owner and currency for every order.")
    if Counter(p["order_id"] for p in payments) != Counter(ids):
        raise ValueError("Expected exactly one payment per order.")
    claims = {r["order_id"]: r for r in refunds}
    if len(claims) != len(refunds) or not claims.keys() <= ids:
        raise ValueError("Orphan or duplicate legacy refund.")
    charges = {p["order_id"]: p for p in payments}
    rows = []
    for o in orders:
        oid = o["order_id"]
        scope = Mapping.model_validate(mapping[str(oid)])
        p = charges[oid]
        claim = claims.get(oid)
        state = claim["status"] if claim else "none"
        amount = Decimal(str(o["amount"]))
        if not (
            amount.is_finite()
            and 0 < amount < Decimal("1e12")
            and amount == amount.quantize(Decimal("0.01")) == Decimal(str(p["amount"]))
            and scope.currency in {"USD", "INR", "EUR"}
            and o["status"] in {"placed", "shipped", "delivered", "cancelled"}
            and p["status"] in {"paid", "pending", "failed", "refunded"}
            and p["method"] in {"card", "paypal"}
            and state in {"none", "requested", "completed", "rejected"}
            and (state == "completed") == (p["status"] == "refunded")
            and (state != "requested" or (o["status"] == "delivered" and p["status"] == "paid"))
        ):
            raise ValueError("Unreconciled legacy state. Review the snapshot before importing.")
        date.fromisoformat(o["order_date"])
        rows.append((scope, o, p, claim if state != "none" else None, amount))
    return rows


def import_snapshot(rows, engine):
    with Session(engine) as db, db.begin():
        if db.scalar(select(Tenant.tenant_id).limit(1)) is not None:
            raise ValueError("Target must be empty.")
        owners = {(scope.tenant_id, scope.customer_id) for scope, *_ in rows}
        db.add_all(Tenant(tenant_id=t, name=f"Legacy {t}") for t in {t for t, _ in owners})
        db.flush()
        db.add_all(
            Customer(tenant_id=t, customer_id=c, name=f"Legacy customer {c}") for t, c in owners
        )
        db.flush()
        for scope, o, p, r, amount in rows:
            ids = dict(
                tenant_id=scope.tenant_id, customer_id=scope.customer_id, order_id=o["order_id"]
            )
            db.add(
                Order(
                    **ids,
                    currency=scope.currency,
                    status=o["status"],
                    recipient=o["customer_name"],
                    order_date=date.fromisoformat(o["order_date"]),
                    amount=amount,
                )
            )
            db.flush()
            db.add(OrderItem(**ids, name=o["item"], quantity=1, unit_price=amount))
            payment = Payment(
                **ids,
                reference=f"legacy-payment-{p['payment_id']}",
                currency=scope.currency,
                status=p["status"],
                method=p["method"],
                amount=amount,
                refunded=amount if p["status"] == "refunded" else Decimal("0"),
            )
            db.add(payment)
            db.flush()
            if r:
                db.add(
                    Refund(
                        **ids,
                        payment_id=payment.payment_id,
                        amount=amount,
                        payment_amount=amount,
                        currency=scope.currency,
                        status=r["status"],
                        reason=r["reason"] or "Legacy request",
                        reference=f"legacy-refund-{r['refund_id']}",
                    )
                )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("owners", type=Path)
    parser.add_argument("--apply-to-empty-staging", action="store_true")
    args = parser.parse_args()
    rows = read_snapshot(args.snapshot, json.loads(args.owners.read_text(encoding="utf-8-sig")))
    totals = Counter()
    for scope, _, _, _, amount in rows:
        totals[scope.currency] += amount
    print(f"Validated {len(rows)} orders. Totals by currency:", dict(totals))
    if args.apply_to_empty_staging:
        engine = get_engine()
        try:
            import_snapshot(rows, engine)
        finally:
            engine.dispose()


if __name__ == "__main__":
    try:
        main()
    except Exception:
        raise SystemExit(
            "Import stopped. Check the snapshot, scope mapping and empty staging target."
        ) from None
