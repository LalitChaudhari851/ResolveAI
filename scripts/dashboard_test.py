"""Disposable loopback server used exclusively by Playwright."""

import os
import secrets
from pathlib import Path
from tempfile import TemporaryDirectory


def main():
    import uvicorn

    os.environ.update(
        RESOLVE_ENV="local",
        RESOLVE_SIGNUP_TENANT="1",
        PYTHON_DOTENV_DISABLED="1",
        RESOLVE_JWT_SECRET=secrets.token_urlsafe(48),
        RESOLVE_PROVIDER="offline",
        RESOLVE_KNOWLEDGE_PROVIDER="synthetic",
        RESOLVE_TOOL_TRANSPORT="direct",
        RESOLVE_BROWSER_ORIGIN="http://127.0.0.1:5193",
        RESOLVE_ARGON_MEMORY="19456",
        RESOLVE_ARGON_TIME="2",
        LANGSMITH_TRACING="false",
        LANGCHAIN_TRACING_V2="false",
        RESOLVE_FALLBACK="",
    )
    from sqlalchemy import select

    from api import app
    from src.backend.seed import seed
    from src.database.engine import default_engine, transaction
    from src.database.models import ApprovalRequest, AuditEvent, IdempotencyRecord, Payment, Refund
    from src.services.security import ROLES, provision

    root = Path(__file__).resolve().parents[1] / ".local"
    root.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=root, ignore_cleanup_errors=True) as folder:
        os.environ["RESOLVE_DATABASE_URL"] = "sqlite:///" + (Path(folder) / "browser.db").as_posix()
        db = default_engine()
        from alembic import command
        from alembic.config import Config

        with db.begin() as conn:
            config = Config("alembic.ini")
            config.attributes["connection"] = conn
            command.upgrade(config, "head")
        from sqlalchemy.orm import Session

        with Session(db) as s:
            seed(s, customers=6, orders=14)
        with transaction(db, write=True) as s:
            for role in ROLES:
                provision(
                    s,
                    role + "@resolve.test",
                    os.environ.pop("QA_" + role.upper()),
                    1,
                    role,
                    1 if role == "customer" else None,
                )

        from scripts.dashboard_data import populate

        populate(db)

        @app.get("/__qa/proof", include_in_schema=False)
        def proof():
            with transaction(db) as s:

                def count(model, **filters):
                    query = select(model).filter_by(tenant_id=1, customer_id=1, **filters)
                    return len(s.scalars(query).all())

                return dict(
                    refunds=len(s.scalars(select(Refund).filter_by(order_id=1001)).all()),
                    requests=count(ApprovalRequest),
                    events=count(AuditEvent),
                    operations=count(IdempotencyRecord, operation="refund.mock"),
                    messages=count(IdempotencyRecord, operation="ticket.message"),
                    total_operations=count(IdempotencyRecord),
                    refunded=str(s.scalar(select(Payment).filter_by(order_id=1001)).refunded),
                )

        uvicorn.run(app, host="127.0.0.1", port=8193, access_log=False, log_level="warning")


if __name__ == "__main__":
    main()
