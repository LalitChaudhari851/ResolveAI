from contextlib import contextmanager
from functools import lru_cache

from sqlalchemy import Engine, create_engine, event, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from src.core.config import database_url
from src.core.exceptions import DatabaseOperationError


def get_engine(db_url: str | None = None) -> Engine:
    url = make_url(db_url or database_url())
    if url.get_backend_name() == "postgresql":
        return create_engine(
            url.set(drivername="postgresql+psycopg"),
            pool_pre_ping=True,
            pool_size=8,
            max_overflow=8,
            pool_timeout=30,
            hide_parameters=True,
            isolation_level="READ COMMITTED",
            connect_args={"connect_timeout": 5},
        )
    if url.get_backend_name() != "sqlite":
        raise ValueError("Unsupported database")
    engine = create_engine(url, connect_args={"timeout": 30}, hide_parameters=True)

    @event.listens_for(engine, "connect")
    def sqlite_connect(dbapi_connection, _):
        dbapi_connection.execute("PRAGMA foreign_keys=ON")

    return engine


@lru_cache(maxsize=1)
def default_engine():
    return get_engine()


def get_session_factory(engine: Engine):
    return sessionmaker(engine, expire_on_commit=False)


@contextmanager
def transaction(engine: Engine, *, write: bool = False):
    try:
        with Session(engine, expire_on_commit=False) as session, session.begin():
            if write and engine.dialect.name == "sqlite":
                session.execute(text("BEGIN IMMEDIATE"))
            yield session
    except SQLAlchemyError as exc:
        raise DatabaseOperationError() from exc


def check_database(engine: Engine):
    with transaction(engine) as db:
        if db.scalar(text("SELECT version_num FROM alembic_version")) != "0007":
            raise DatabaseOperationError()
        db.execute(text("SELECT 1 FROM payments WHERE 1=0"))
        db.execute(text("SELECT 1 FROM workflows WHERE 1=0"))
        db.execute(text("SELECT 1 FROM workflow_checkpoints WHERE 1=0"))
        db.execute(text("SELECT 1 FROM approval_requests WHERE 1=0"))
        db.execute(text("SELECT 1 FROM tenant_memberships WHERE 1=0"))
        db.execute(text("SELECT 1 FROM user_sessions WHERE 1=0"))
        db.execute(text("SELECT 1 FROM ticket_messages WHERE 1=0"))
