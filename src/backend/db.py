"""Compatibility exports for existing data tools and isolated tests."""

from src.database.engine import get_engine, get_session_factory
from src.database.models import Base, Order, Payment, Refund

__all__ = ["Base", "Order", "Payment", "Refund", "get_engine", "get_session_factory", "init_db"]


def init_db(engine):
    """Only for new SQLite fixtures. Application schemas use Alembic."""
    if engine.dialect.name != "sqlite":
        raise ValueError("Use Alembic to initialize PostgreSQL.")
    Base.metadata.create_all(engine)
