from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Engine

from src.auth_api import allowed
from src.database.engine import default_engine
from src.services.approval_policy import Actor
from src.services.approval_queries import (
    Detail,
    History,
    Page,
    Status,
    detail,
    expire_due,
    history,
    queue,
)
from src.services.approvals import decide_and_resume, resume_review

router = APIRouter(prefix="/v1/approvals", tags=["Synthetic approvals"])
Database = Annotated[Engine, Depends(default_engine)]


Principal = Annotated[Actor, Depends(allowed("reviews.read"))]


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, strict=True)
    version: int = Field(ge=1)
    reason: str = Field(min_length=1, max_length=300)


class ChatReply(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, strict=True)
    session_id: str = Field(min_length=1, max_length=128)
    version: int = Field(ge=1)
    answer: Literal["yes", "no"]


@router.post("/{approval_id}/reply", response_model=Detail)
def reply(approval_id: str, body: ChatReply, db: Database, actor: Principal):
    """Resolve a direct reply to a specific refund prompt through the normal decision path."""
    action = "confirm" if body.answer == "yes" else "cancel"
    decide_and_resume(
        db,
        actor,
        approval_id,
        action,
        body.version,
        f"Customer replied {body.answer} to the refund request in chat.",
        chat_session=body.session_id,
    )
    return detail(db, actor, approval_id)


@router.get("", response_model=Page)
def approvals(
    db: Database,
    actor: Principal,
    status: Status | None = None,
    offset: int = Query(0, ge=0),
    limit: int = Query(25, ge=1, le=100),
    since: datetime | None = None,
    until: datetime | None = None,
    search: str | None = Query(None, max_length=32),
    minimum: Decimal | None = Query(None, ge=0, le=999999999999),
    maximum: Decimal | None = Query(None, ge=0, le=999999999999),
    sort: Literal["newest", "oldest", "highest", "lowest"] = "newest",
):
    return queue(db, actor, status, offset, limit, since, until, search, minimum, maximum, sort)


@router.post("/expire-due")
def expire(db: Database, actor: Principal) -> dict[str, int]:
    return {"processed": expire_due(db, actor)}


@router.get("/{approval_id}", response_model=Detail)
def approval(approval_id: str, db: Database, actor: Principal):
    return detail(db, actor, approval_id)


@router.get("/{approval_id}/history", response_model=list[History])
def events(approval_id: str, db: Database, actor: Principal):
    return history(db, actor, approval_id)


def decision_endpoint(action):
    def apply(approval_id: str, body: Decision, db: Database, actor: Principal):
        decide_and_resume(db, actor, approval_id, action, body.version, body.reason)
        return detail(db, actor, approval_id)

    return apply


for operation in ("approve", "confirm", "reject", "cancel"):
    router.add_api_route(
        "/{approval_id}/" + operation,
        decision_endpoint(operation),
        methods=["POST"],
        name=operation + "_refund",
        response_model=Detail,
    )


@router.post("/{approval_id}/resume", response_model=Detail)
def resume(approval_id: str, db: Database, actor: Principal):
    resume_review(db, actor, approval_id)
    return detail(db, actor, approval_id)
