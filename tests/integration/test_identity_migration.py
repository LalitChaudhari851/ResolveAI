import secrets

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import select
from sqlalchemy.orm import Session

from src.backend import bootstrap
from src.backend.seed import seed
from src.database.models import ApprovalRequest, Membership, Snapshot, User
from src.workflows.runtime import turn
from tests.conftest import migrate


def test_phase_four_pending_preserved_without_accounts(database, owner):
    cfg = Config("alembic.ini")
    with database.begin() as c:
        cfg.attributes["connection"] = c
        command.upgrade(cfg, "0003")
    with Session(database) as s:
        seed(s, orders=10)
    r = turn(database, owner, "Refund order 1001")
    assert r["approval_status"] == "PENDING"
    migrate(database)
    migrate(database, "check")
    with Session(database) as s:
        assert not s.scalar(select(User)) and not s.scalar(select(Membership))
        a = s.get(ApprovalRequest, r["approval_id"])
        assert a.status == "PENDING" and s.get(Snapshot, a.checkpoint_id)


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
