"""Short transactions for scoped conversation ownership, run leases and progress."""

import os
from datetime import datetime, timedelta
from hashlib import sha256
from uuid import uuid4

from sqlalchemy import delete, select

from src.core.exceptions import IdempotencyConflictError, ResourceNotFoundError, WorkflowConflict
from src.database.engine import transaction
from src.database.models import (
    ApprovalRequest,
    Conversation,
    Customer,
    Message,
    Snapshot,
    ThreadPreference,
    Workflow,
    now,
)
from src.workflows.types import Limits


def owned(db, model, principal, lock=False, **filters):
    stmt = select(model).filter_by(**principal.model_dump(), **filters)
    row = db.scalar(stmt.with_for_update() if lock else stmt)
    if row is None:
        raise ResourceNotFoundError()
    return row


def history(db, principal, cid, limits):
    stmt = select(Message).filter_by(**principal.model_dump(), conversation_id=cid)
    rows = db.scalars(stmt.order_by(Message.id.desc()).limit(limits.history * 2))
    out = []
    left = limits.chars
    for m in rows:
        if left <= 0:
            break
        out.append(dict(role=m.role, content=m.body[-left:]))
        left -= len(m.body)
    return out[::-1]


def ensure_visible(db, cid):
    pref = db.get(ThreadPreference, cid)
    if pref and pref.deleted_at:
        raise ResourceNotFoundError()


def conversation(engine, principal, session_id):
    with transaction(engine) as db:
        c = owned(db, Conversation, principal, session_id=session_id)
        ensure_visible(db, c.id)
        return dict(
            session_id=session_id,
            status=c.status,
            last_order_id=c.last_order,
            last_payment_id=c.last_payment,
            pending=c.pending,
            active_workflow=c.active,
            messages=history(db, principal, c.id, Limits.configured()),
        )


def inspect_run(engine, principal, wid):
    with transaction(engine) as db:
        w = owned(db, Workflow, principal, id=wid)
        ensure_visible(db, w.conversation_id)
        return dict(
            workflow_id=wid,
            status=w.status,
            category=w.error,
            counters=w.counters,
            result=w.output,
            request_id=w.request_id,
            mode=w.settings["mode"],
        )


def by_request(engine, principal, request_id):
    with transaction(engine) as db:
        w = owned(db, Workflow, principal, request_id=request_id)
        ensure_visible(db, w.conversation_id)
        return dict(workflow_id=w.id, status=w.status)


def begin(
    engine, principal, session_id, message, request_id, limits, mode, command=None, intake=None
):
    if mode not in {"multi", "single"}:
        raise WorkflowConflict()
    owner = principal.model_dump()
    fingerprint = sha256((message + str(command or intake or {})).encode()).hexdigest()
    with transaction(engine, write=True) as db:
        owned(db, Customer, principal, lock=True)
        existing = db.scalar(select(Workflow).filter_by(**owner, request_id=request_id))
        if existing:
            c = owned(db, Conversation, principal, id=existing.conversation_id)
            ensure_visible(db, c.id)
            if existing.fingerprint != fingerprint or (session_id and session_id != c.session_id):
                raise IdempotencyConflictError()
            if existing.output:
                return existing.output
            raise WorkflowConflict("Request in progress. Inspect the original workflow.")
        alias = session_id or uuid4().hex
        c = db.scalar(select(Conversation).filter_by(**owner, session_id=alias).with_for_update())
        if c is None:
            c = Conversation(**owner, id=uuid4().hex, session_id=alias)
            db.add(c)
            db.flush()
        ensure_visible(db, c.id)
        if c.active:
            raise WorkflowConflict()
        wid = uuid4().hex
        deadline = now() + timedelta(seconds=limits.seconds)
        w = Workflow(
            **owner,
            id=wid,
            conversation_id=c.id,
            request_id=request_id,
            fingerprint=fingerprint,
            status="running",
            deadline=deadline,
            lease_until=deadline + timedelta(seconds=5),
            settings=dict(
                mode=mode,
                limits=limits.model_dump(),
                command=command,
                intake=intake,
                user_id=principal.user_id,
            ),
        )
        c.active = wid
        c.status = "running"
        db.add(w)
        db.flush()
        db.add(Message(**owner, conversation_id=c.id, workflow_id=wid, role="user", body=message))
        return w


def resume(engine, principal, wid, *, public=False):
    with transaction(engine, write=True) as db:
        w = owned(db, Workflow, principal, lock=True, id=wid)
        if w.settings.get("user_id") != principal.user_id and not (
            w.output and w.status != "waiting"
        ):
            raise ResourceNotFoundError()
        if public:
            ensure_visible(db, w.conversation_id)
        if public and w.settings.get("command"):
            raise ResourceNotFoundError()
        if w.status == "waiting":
            a = owned(db, ApprovalRequest, principal, lock=True, workflow_id=w.id)
            if a.status == "PENDING":
                return w.output
            w.deadline += now() - datetime.fromisoformat(w.settings["paused_at"])
            w.output = None
        elif w.output:
            return w.output
        elif w.status != "interrupted" and not (w.status == "running" and w.lease_until < now()):
            raise WorkflowConflict()
        c = owned(db, Conversation, principal, lock=True, id=w.conversation_id)
        if c.active != wid and "paused_at" not in w.settings:
            raise WorkflowConflict()
        w.generation += 1
        w.status = "running"
        w.error = None
        # A review resume contains only local SQL, so a lost worker can be
        # reclaimed while the remaining execution budget is still usable.
        lease = 10 if "paused_at" in w.settings else w.settings["limits"]["seconds"] + 5
        w.lease_until = now() + timedelta(seconds=lease)
        return w


class Run:
    def __init__(self, engine, principal, w):
        self.engine = engine
        self.principal = principal
        self.owner = principal.model_dump()
        self.w = w
        self.limits = Limits(**w.settings["limits"])
        self.mode = w.settings["mode"]

    def current(self, db, lock=True):
        w = owned(db, Workflow, self.principal, lock=lock, id=self.w.id)
        if w.generation != self.w.generation or w.status != "running":
            raise WorkflowConflict()
        return w

    def initial(self):
        with transaction(self.engine) as db:
            w = self.current(db, False)
            c = owned(db, Conversation, self.principal, id=w.conversation_id)
            messages = history(db, self.principal, c.id, self.limits)
            m = owned(db, Message, self.principal, workflow_id=w.id, role="user")
            # Keep the order reference separate from pending read tasks.
            refund_order = c.pending[0].get("refund_order") if len(c.pending) == 1 else None
            return dict(
                **self.owner,
                conversation_id=c.id,
                workflow_id=w.id,
                request_id=w.request_id,
                message=m.body,
                history=messages[:-1],
                awaiting=[] if refund_order else c.pending,
                awaiting_refund=refund_order,
                last_order=c.last_order,
                iteration=0,
                mode=self.mode,
                status="planning",
                results=[],
                usage={},
                model={},
                error=None,
            )

    def spend(self, kind, label):
        """Reserve attempts before dispatch. Counters survive even a lost graph step."""
        with transaction(self.engine, write=True) as db:
            w = self.current(db)
            counters = w.counters
            if now() >= w.deadline:
                return "deadline"
            if counters.get(kind, 0) >= getattr(self.limits, kind):
                return kind + "_limit"
            if counters.get(label, 0) > self.limits.retries:
                return "retry_limit"
            w.counters = {
                **counters,
                kind: counters.get(kind, 0) + 1,
                label: counters.get(label, 0) + 1,
            }
        return None

    def remaining(self):
        with transaction(self.engine) as db:
            counts = self.current(db, False).counters
            return {
                k: getattr(self.limits, k) - counts.get(k, 0)
                for k in ("tools", "models", "iterations")
            }

    def interrupt(self, category):
        with transaction(self.engine, write=True) as db:
            w = self.current(db)
            w.status = "interrupted"
            w.error = category
            c = owned(db, Conversation, self.principal, lock=True, id=w.conversation_id)
            if c.active == w.id:
                c.status = "interrupted"

    def finish(self, out, orders, payments, awaiting):
        with transaction(self.engine, write=True) as db:
            w = self.current(db)
            c = owned(db, Conversation, self.principal, lock=True, id=w.conversation_id)
            resumed = "paused_at" in w.settings
            if not resumed:
                if c.active != w.id:
                    raise WorkflowConflict()
                if orders:
                    c.last_order = next(iter(orders)) if len(orders) == 1 else None
                if payments:
                    c.last_payment = next(iter(payments)) if len(payments) == 1 else None
                c.active = None
                c.pending = awaiting
                c.status = "open" if out["status"] == "waiting" else out["status"]
            w.status = out["status"]
            if w.status == "waiting":
                w.settings = {**w.settings, "paused_at": now().isoformat()}
            out.update(
                session_id=c.session_id,
                workflow_id=w.id,
                request_id=w.request_id,
                mode=self.mode,
                counters=w.counters,
            )
            if resumed:
                message = owned(db, Message, self.principal, workflow_id=w.id, role="assistant")
                message.body = out["reply"]
            else:
                db.add(
                    Message(
                        **self.owner,
                        conversation_id=c.id,
                        workflow_id=w.id,
                        role="assistant",
                        body=out["reply"],
                    )
                )
            from src.workflows.telemetry import snapshot

            if not resumed or "inference" not in w.settings:
                w.settings = {**w.settings, "inference": snapshot(w, out)}
            w.output = out
            # Only interrupted/running runs need replay data after the response commits.
            if w.status != "waiting" and os.getenv("RESOLVE_KEEP_FINISHED_CHECKPOINTS", "0") != "1":
                db.execute(delete(Snapshot).filter_by(**self.owner, workflow_id=w.id))
        return out
