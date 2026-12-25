"""Server-owned business scope with optional runtime identity references."""

import os
from datetime import UTC, datetime, timedelta
from pathlib import Path

from dotenv import load_dotenv
from pydantic import BaseModel, ConfigDict, Field, PositiveInt

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
GROQ_MODEL = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile")

TICKET_PRIORITIES = ("normal", "high", "urgent")
SLA_HOURS: dict[str, int] = {
    "urgent": 4,
    "high": 24,
    "normal": 72,
}


def default_sla_due(priority: str, created_at: datetime) -> datetime:
    if priority not in SLA_HOURS:
        raise ValueError(f"Unsupported ticket priority: {priority}")
    base = created_at.replace(tzinfo=UTC) if created_at.tzinfo is None else created_at.astimezone(UTC)
    return base + timedelta(hours=SLA_HOURS[priority])


class Identity(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)
    tenant_id: PositiveInt
    customer_id: PositiveInt
    user_id: str | None = Field(default=None, exclude=True)
    session_id: str | None = Field(default=None, exclude=True, repr=False)


def demo_identity() -> Identity:
    return Identity(
        tenant_id=int(os.getenv("RESOLVE_DEMO_TENANT", "1")),
        customer_id=int(os.getenv("RESOLVE_DEMO_CUSTOMER", "1")),
    )


def database_url() -> str:
    # Never silently adopt an existing legacy database or its environment override.
    return os.getenv("RESOLVE_DATABASE_URL") or f"sqlite:///{(ROOT / 'resolveai.db').as_posix()}"
