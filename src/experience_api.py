"""Safe tenant notifications from existing events, with no free-text payloads."""

from fastapi import APIRouter
from pydantic import Field
from sqlalchemy import String, cast, select

from src.auth_api import Database, Input, Principal
from src.core.exceptions import InvalidRequestError, ResourceNotFoundError, WorkflowConflict
from src.database.engine import transaction
from src.database.models import (
    ApprovalEvent,
    Conversation,
    NotificationRead,
    SecurityEvent,
    SupportTicket,
    ThreadPreference,
    Workflow,
    now,
)
from src.services.approvals import expire_due
from src.services.chat import safe_text
from src.services.security import audit, check_actor, require

router = APIRouter(prefix="/v1", tags=["Workspace activity"])


class Rename(Input):
    title: str = Field(min_length=1, max_length=90)


def change(db, actor, sid, title=None):
    with transaction(db, write=True) as s:
        check_actor(s, actor, "chat", True)
        c = s.scalar(
            select(Conversation).filter_by(**actor.scope(), session_id=sid).with_for_update()
        )
        if not c:
            raise ResourceNotFoundError()
        pref = s.get(ThreadPreference, c.id)
        if pref and pref.deleted_at:
            raise ResourceNotFoundError()
        if not pref:
            pref = ThreadPreference(**actor.scope(), conversation_id=c.id)
            s.add(pref)
        c.updated_at = now()
        if title is None:
            if c.active:
                raise WorkflowConflict("Wait for the current turn to finish.")
            pref.deleted_at = now()
        else:
            if not title.strip():
                raise InvalidRequestError()
            pref.title = safe_text(title.strip())[:90]
        audit(
            s,
            "thread.deleted" if title is None else "thread.renamed",
            actor.tenant_id,
            actor.user_id,
            "conversation",
            c.id,
        )
        return {"saved": True}


@router.patch("/dashboard/threads/{sid}")
def rename(sid: str, body: Rename, actor: Principal, db: Database):
    return change(db, actor, sid, body.title)


@router.delete("/dashboard/threads/{sid}")
def hide(sid: str, actor: Principal, db: Database):
    return change(db, actor, sid)


def recent(s, actor):
    scope = actor.scope()
    events = []
    a = ApprovalEvent
    for id, status, aid, date in s.execute(
        select(a.id, a.status, a.approval_id, a.created_at)
        .filter_by(**scope)
        .where(a.status.in_(("APPROVED", "REJECTED", "EXPIRED")))
        .order_by(a.created_at.desc(), a.id.desc())
        .limit(50)
    ):
        events.append(dict(id=f"review-{id}", kind=status, approval=aid, date=date))
    t = SupportTicket
    for tid, date in s.execute(
        select(t.ticket_id, t.created_at)
        .filter_by(**scope)
        .where(t.workflow_ref.in_(select(Workflow.id).filter_by(**scope)))
        .order_by(t.created_at.desc(), t.ticket_id.desc())
        .limit(50)
    ):
        events.append(dict(id=f"ticket-{tid}", kind="ESCALATED", ticket=tid, date=date))
    e = SecurityEvent
    escalations = (
        select(e.id, t.ticket_id, e.created_at)
        .select_from(t)
        .filter_by(**scope)
        .join(e, (e.tenant_id == t.tenant_id) & (e.resource_id == cast(t.ticket_id, String)))
        .where(
            e.resource == "ticket", e.kind == "ticket.updated", e.reason.contains("priority=urgent")
        )
        .order_by(e.created_at.desc(), e.id.desc())
        .limit(50)
    )
    for id, tid, date in s.execute(escalations):
        events.append(dict(id=f"urgent-{id}", kind="ESCALATED", ticket=tid, date=date))
    return sorted(events, key=lambda x: (x["date"], x["id"]), reverse=True)[:50]


@router.get("/notifications")
def notifications(db: Database, actor: Principal):
    require(actor, "tickets.read")
    expire_due(db, actor)
    with transaction(db) as s:
        events = recent(s, actor)
        seen = set(
            s.scalars(
                select(NotificationRead.event_key)
                .filter_by(tenant_id=actor.tenant_id, user_id=actor.user_id)
                .where(NotificationRead.event_key.in_([e["id"] for e in events]))
            )
        )
        return [dict(**e, read=e["id"] in seen) for e in events]


@router.post("/notifications/{event_key}/read")
def mark(event_key: str, db: Database, actor: Principal):
    with transaction(db, write=True) as s:
        check_actor(s, actor, "tickets.read", True)
        if not any(e["id"] == event_key for e in recent(s, actor)):
            raise ResourceNotFoundError()
        key = dict(tenant_id=actor.tenant_id, user_id=actor.user_id, event_key=event_key)
        if not s.get(NotificationRead, key):
            s.add(NotificationRead(**key))
        return {"read": True}
