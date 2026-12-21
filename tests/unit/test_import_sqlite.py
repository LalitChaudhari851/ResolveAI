import sqlite3
from decimal import Decimal

import pytest
from sqlalchemy.orm import Session

from src.backend.import_sqlite import import_snapshot, read_snapshot
from src.database.engine import get_engine
from src.database.models import Base, Payment, Refund


@pytest.fixture
def legacy(tmp_path):
    file = tmp_path / "snapshot.db"
    db = sqlite3.connect(file)
    db.executescript("""
    CREATE TABLE orders(order_id,customer_name,item,status,order_date,amount);
    INSERT INTO orders VALUES(42,'Customer','Item','delivered','2026-01-01',12.34);
    CREATE TABLE payments(payment_id,order_id,status,method,amount);
    INSERT INTO payments VALUES(1,42,'paid','card',12.34);
    CREATE TABLE refunds(refund_id,order_id,status,reason);
    INSERT INTO refunds VALUES(1,42,'none',NULL);
    """)
    db.close()
    return file


MAPPING = {"42": {"tenant_id": 1, "customer_id": 1, "currency": "USD"}}


def test_preserves_source_and_refuses_merge(legacy):
    source = legacy.read_bytes()
    with pytest.raises(ValueError):
        read_snapshot(legacy, {})
    rows = read_snapshot(legacy, MAPPING)
    engine = get_engine("sqlite://")
    Base.metadata.create_all(engine)
    import_snapshot(rows, engine)
    with pytest.raises(ValueError):
        import_snapshot(rows, engine)
    with Session(engine) as db:
        assert db.get(Payment, 1).amount == Decimal("12.34")
        assert db.get(Refund, 1) is None
    engine.dispose()
    assert legacy.read_bytes() == source


def test_legacy_ambiguity_stops_import(legacy):
    db = sqlite3.connect(legacy)
    db.execute("UPDATE payments SET amount=13.25")
    db.commit()
    db.close()
    with pytest.raises(ValueError):
        read_snapshot(legacy, MAPPING)
