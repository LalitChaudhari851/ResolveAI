"""Approval business state. The graph can request review but never grant it."""

import json
import re
from datetime import timedelta
from hashlib import sha256
from uuid import uuid4

from sqlalchemy import select

from src.core.config import Identity
from src.core.exceptions import (
    BusinessError,
    DatabaseOperationError,
    DuplicateRefundError,
    InvalidRequestError,
    ResourceNotFoundError,
    WorkflowConflict,
)
from src.database.engine import transaction
from src.database.models import (
    ApprovalDecision,
    ApprovalEvent,
    ApprovalRequest,
    Conversation,
    IdempotencyRecord,
    Message,
    Refund,
    Snapshot,
    SupportTicket,
    Workflow,
    now,
)
from src.database.repositories import Repository
from src.logging_config import request_context
from src.schemas.refund import RefundRequest, RefundResult
from src.services import security
from src.services.approval_policy import Actor, Policy, ReviewRequired, authorize, demo_enabled
from src.services.chat import safe_text
from src.services.refund_service import _balance, apply_locked
from src.workflows.refund_clarification import reason_category

ALLOWED = {
    "PENDING": {"APPROVED", "REJECTED", "CANCELLED", "EXPIRED"},
    "APPROVED": {"EXECUTING", "EXPIRED", "REVALIDATION_FAILED"},
    "EXECUTING": {"COMPLETED", "REVALIDATION_FAILED", "FAILED", "EXPIRED"},
}
TERMINAL = {"COMPLETED", "REVALIDATION_FAILED", "EXPIRED", "CANCELLED", "REJECTED", "FAILED"}
ACTIONS = {
    "approve": "APPROVED",
    "confirm": "APPROVED",
    "reject": "REJECTED",
    "cancel": "CANCELLED",
}


def owner(a):
    return Identity(tenant_id=a.tenant_id, customer_id=a.customer_id)


def fingerprint(a):
    fields = [
        a.id,
        a.tenant_id,
        a.customer_id,
        a.conversation_id,
        a.workflow_id,
        a.operation,
        a.order_id,
        a.payment_id,
        f"{a.payment_amount:.2f}",
        f"{a.balance:.2f}",
        f"{a.amount:.2f}",
        a.currency,
        a.reason,
        a.level,
        a.risk,
        a.policy,
        a.requester,
        a.key,
        a.expires_at.isoformat(),
    ]
    return sha256(json.dumps(fields, separators=(",", ":")).encode()).hexdigest()


def find(db, actor, aid, lock=False):
    stmt = select(ApprovalRequest).filter_by(**actor.scope(), id=aid)
    row = db.scalar(stmt.with_for_update() if lock else stmt)
    if not row:
        raise ResourceNotFoundError()
    return row


def transition(db, a, status, reason, actor=None):
    old = a.status
    if (old is None and status != "PENDING") or (old and status not in ALLOWED.get(old, set())):
        raise WorkflowConflict()
    a.version = (a.version or 0) + 1
    a.status = status
    a.outcome = reason
    db.flush()
    db.add(
        ApprovalEvent(
            **owner(a).model_dump(),
            approval_id=a.id,
            workflow_id=a.workflow_id,
            version=a.version,
            actor=actor.identifier if actor else "system",
            role=actor.role if actor else "system",
            previous=old,
            status=status,
            reason=reason,
            refund_id=a.refund_id,
            correlation_id=request_context.get().get("correlation_id", a.workflow_id),
        )
    )


def proposal(a):
    return dict(
        success=True,
        status="requested",
        approval_id=a.id,
        order_id=a.order_id,
        payment_id=a.payment_id,
        amount=f"{a.amount:.2f}",
        currency=a.currency,
        level=a.level,
    )


def suspicious(db, repo, oid, reason):
    if re.search(r"fraud|dispute|duplicate|twice|suspicious|unauthori[sz]ed", reason, re.I):
        return True
    if any(r.status == "rejected" for r in repo.refunds(oid)):
        return True
    tickets = db.scalars(select(SupportTicket).filter_by(**repo.owner, order_id=oid, status="open"))
    return any(t.priority in {"high", "urgent"} for t in tickets)


def cumulative(db, policy, payment, amount, exclude=None):
    # Payment is locked. Completed effects are already in its counter.
    statuses = ["APPROVED", "EXECUTING"]
    if policy.include_pending:
        statuses.append("PENDING")
    stmt = select(ApprovalRequest).where(
        ApprovalRequest.payment_id == payment.payment_id,
        ApprovalRequest.tenant_id == payment.tenant_id,
        ApprovalRequest.customer_id == payment.customer_id,
        ApprovalRequest.status.in_(statuses),
        ApprovalRequest.id != exclude,
    )
    total = payment.refunded + amount
    for other in db.scalars(stmt):
        if other.expires_at > now() and not (other.status == "EXECUTING" and receipt(db, other)):
            total += other.amount
    return min(total, payment.amount)


def create_approval_request(run, cmd: RefundRequest):
    policy = Policy.load()
    expire_due(run.engine, Actor.customer(run.principal), order_id=cmd.order_id)
    with transaction(run.engine, write=True) as db:
        w = run.current(db)
        security.check_owner(db, run.principal, "refund.request", True)
        existing = db.scalar(select(ApprovalRequest).filter_by(**run.owner, workflow_id=w.id))
        if existing:
            if (
                existing.order_id != cmd.order_id
                or (cmd.amount is not None and existing.amount != cmd.amount)
                or existing.fingerprint != fingerprint(existing)
            ):
                raise WorkflowConflict()
            return proposal(existing)
        actor = Actor.customer(run.principal)
        replaced = None
        if edit := w.settings.get("revision"):
            if edit["order"] != cmd.order_id or edit["amount"] != f"{cmd.amount:.2f}":
                raise WorkflowConflict()
            replaced = find(db, actor, edit["id"], True)
            if (
                replaced.conversation_id != w.conversation_id
                or replaced.requester != actor.identifier
                or replaced.status != "PENDING"
                or replaced.expires_at <= now()
            ):
                raise WorkflowConflict()
            # Cancellation and replacement either both commit or both roll back.
            _decide_locked(
                db,
                actor,
                replaced.id,
                "cancel",
                edit["version"],
                "Replaced by a corrected refund request.",
            )
            if replaced.status != "CANCELLED":
                raise WorkflowConflict()
        repo = Repository(db, run.principal)
        order = repo.order(cmd.order_id, lock=True)
        payment = repo.payment(cmd.order_id, lock=True)
        balance = _balance(repo, order, payment)
        amount = balance if cmd.amount is None else cmd.amount
        if amount > balance or (cmd.currency and cmd.currency != payment.currency):
            raise ReviewRequired()
        if db.scalar(
            select(ApprovalRequest.id).where(
                ApprovalRequest.tenant_id == payment.tenant_id,
                ApprovalRequest.customer_id == payment.customer_id,
                ApprovalRequest.payment_id == payment.payment_id,
                ApprovalRequest.amount == amount,
                ApprovalRequest.status.in_(ALLOWED.keys()),
            )
        ):
            raise DuplicateRefundError()
        reason = replaced.reason if replaced else safe_text(cmd.reason)[:300]
        if not w.settings.get("intake"):
            message = db.scalar(
                select(Message.body).filter_by(**run.owner, workflow_id=w.id, role="user")
            )
            categories = {reason_category(message), w.settings.get("refund_reason")}
            if "dispute" in categories:
                reason = "Dispute reported by customer"
            elif "damage" in categories:
                reason = "Damage reported by customer"
        level, risk = policy.classify(
            cumulative(db, policy, payment, amount),
            payment.currency,
            suspicious(db, repo, cmd.order_id, reason)
            or bool(replaced and replaced.risk == "flagged"),
        )
        aid = uuid4().hex
        a = ApprovalRequest(
            **run.owner,
            id=aid,
            workflow_id=w.id,
            conversation_id=w.conversation_id,
            operation="refund",
            order_id=order.order_id,
            payment_id=payment.payment_id,
            payment_amount=payment.amount,
            balance=balance,
            amount=amount,
            currency=payment.currency,
            reason=reason,
            level=level,
            risk=risk,
            policy=policy.version,
            requester=actor.identifier,
            expires_at=now() + timedelta(seconds=policy.seconds),
            key="approval:" + aid,
        )
        a.fingerprint = fingerprint(a)
        db.add(a)
        transition(db, a, "PENDING", "Refund requested", actor)
        if actor.user_id:
            security.audit(db, "approval.request", actor.tenant_id, actor.user_id, "approval", a.id)
        return proposal(a)


def bind_interrupt(run, aid):
    """Record the exact checkpoint immediately preceding the interrupt."""
    with transaction(run.engine, write=True) as db:
        w = run.current(db)
        a = find(db, Actor.customer(run.principal), aid, True)
        if a.workflow_id != w.id or a.conversation_id != w.conversation_id:
            raise WorkflowConflict()
        checkpoint = db.scalar(
            select(Snapshot.id)
            .filter_by(**run.owner, workflow_id=w.id)
            .order_by(Snapshot.id.desc())
        )
        if not checkpoint:
            raise WorkflowConflict()
        a.checkpoint_id = checkpoint
        return a.status


def expire_due(engine, actor, *, aid=None, order_id=None):
    return _expire_batch(engine, actor.scope(), aid=aid, order_id=order_id)


def expire_idle(engine):
    """Internal housekeeping across idle tenants. No user-provided scope."""
    return _expire_batch(engine, {})


def _expire_batch(engine, scope, *, aid=None, order_id=None):
    from src.workflows.runtime import recover

    a = ApprovalRequest
    stmt = (
        select(a)
        .filter_by(**scope)
        .where(a.status.in_(["PENDING", "APPROVED"]), a.expires_at <= now())
    )
    if aid:
        stmt = stmt.where(a.id == aid)
    if order_id:
        stmt = stmt.where(a.order_id == order_id)
    # Avoid reserving the SQLite writer on every empty poll.
    with transaction(engine) as db:
        if not db.scalar(stmt.with_only_columns(a.id).limit(1)):
            return 0
    # Recheck under lock. Wake only checkpoints this transaction expired.
    # An EXECUTING row may already have a committed receipt.
    with transaction(engine, write=True) as db:
        expired = list(db.scalars(stmt.order_by(a.expires_at, a.id).limit(100).with_for_update()))
        for row in expired:
            transition(db, row, "EXPIRED", "Review window expired")
    for row in expired:
        principal = owner(row)
        if row.requester.startswith("user:"):
            principal = principal.model_copy(update={"user_id": row.requester[5:]})
        try:
            recover(engine, principal, row.workflow_id)
        except WorkflowConflict:
            # A live workflow lease owns completion. The expiry is durable.
            continue
    return len(expired)


def expire_request(engine, actor, aid):
    with transaction(engine, write=True) as db:
        a = find(db, actor, aid, True)
        if a.status in {"PENDING", "APPROVED"} and now() >= a.expires_at:
            transition(db, a, "EXPIRED", "Review window expired")
        return a


def _check_chat_prompt(db, actor, a, session_id):
    from src.workflows.storage import ensure_visible

    security.require(actor, "chat")
    if actor.role != "customer" or actor.identifier != a.requester:
        raise security.Forbidden()
    # The same lock serializes new turns and thread removal. Never search
    # backwards for a different pending proposal when the conversation changes.
    thread = db.scalar(
        select(Conversation)
        .filter_by(**actor.scope(), id=a.conversation_id, session_id=session_id)
        .with_for_update()
    )
    if not thread:
        raise ResourceNotFoundError()
    ensure_visible(db, thread.id)
    last = db.scalar(
        select(Message)
        .filter_by(**actor.scope(), conversation_id=thread.id)
        .order_by(Message.id.desc())
        .limit(1)
    )
    if thread.active or not last or last.role != "assistant" or last.workflow_id != a.workflow_id:
        raise WorkflowConflict(
            "The conversation changed. Check the refund request before deciding."
        )


def decide(engine, actor, aid, action, version, reason, *, chat_session=None):
    reason = safe_text(reason.strip())[:300]
    if not reason or action not in ACTIONS:
        raise InvalidRequestError()
    with transaction(engine, write=True) as db:
        return _decide_locked(db, actor, aid, action, version, reason, chat_session)


def _decide_locked(db, actor, aid, action, version, reason, chat_session=None):
    a = find(db, actor, aid, True)
    if actor.user_id:
        security.check_actor(db, actor, "reviews.read", True)
        if not a.requester.startswith("user:"):
            raise WorkflowConflict("Legacy proposal requires a fresh request.")
    elif not demo_enabled():
        raise security.Forbidden()
    authorize(a, actor, action)
    if chat_session is not None:
        _check_chat_prompt(db, actor, a, chat_session)
    previous = db.get(ApprovalDecision, a.id)
    if previous:
        if (previous.action, previous.version, previous.reviewer, previous.reason) == (
            action,
            version,
            actor.identifier,
            reason,
        ):
            return a
        raise WorkflowConflict()
    if (
        db.scalar(select(Workflow.status).filter_by(**owner(a).model_dump(), id=a.workflow_id))
        != "waiting"
    ):
        raise WorkflowConflict()
    if a.version != version or a.status != "PENDING" or not a.checkpoint_id:
        raise WorkflowConflict()
    if a.fingerprint != fingerprint(a):
        raise WorkflowConflict()
    if now() >= a.expires_at:
        transition(db, a, "EXPIRED", "Review window expired")
        return a
    db.add(
        ApprovalDecision(
            **owner(a).model_dump(),
            approval_id=aid,
            action=action,
            version=version,
            reviewer=actor.identifier,
            role=actor.role,
            reason=reason,
            fingerprint=a.fingerprint,
        )
    )
    transition(db, a, ACTIONS[action], reason, actor)
    if actor.user_id:
        security.audit(db, "approval." + action, a.tenant_id, actor.user_id, "approval", a.id)
    return a


def revalidate_approval(db, run, a):
    repo = Repository(db, run.principal)
    decision = db.get(ApprovalDecision, a.id)
    if not decision or decision.action not in {"approve", "confirm"}:
        raise ReviewRequired()
    if a.requester.startswith("user:"):
        if not decision.reviewer.startswith("user:"):
            raise ReviewRequired()
        requester = security.live_actor(db, a.requester[5:], a.tenant_id, lock=True)
        actor = security.live_actor(db, decision.reviewer[5:], a.tenant_id, lock=True)
        if (
            requester.role != "customer"
            or requester.customer_id != a.customer_id
            or run.w.settings.get("user_id") != requester.user_id
            or actor.role != decision.role
        ):
            raise ReviewRequired()
    elif demo_enabled() and not run.w.settings.get("user_id"):
        requester = Actor.customer(run.principal)
        actor = requester if decision.role == "customer" else Actor(a.tenant_id, decision.role)
    else:
        raise ReviewRequired()
    authorize(a, actor, decision.action)
    order = repo.order(a.order_id, lock=True)
    payment = repo.payment(a.order_id, lock=True)
    balance = _balance(repo, order, payment)
    policy = Policy.load()
    if (
        a.requester != requester.identifier
        or a.operation != "refund"
        or a.fingerprint != fingerprint(a)
        or decision.fingerprint != a.fingerprint
        or decision.reviewer != actor.identifier
        or decision.version + 2 != a.version
        or decision.created_at >= a.expires_at
        or a.policy != policy.version
        or a.payment_id != payment.payment_id
        or a.payment_amount != payment.amount
        or a.balance != balance
        or a.amount > balance
        or payment.currency != a.currency
        or a.key != "approval:" + a.id
        or (a.level, a.risk)
        != policy.classify(
            cumulative(db, policy, payment, a.amount, a.id),
            a.currency,
            suspicious(db, repo, a.order_id, a.reason),
        )
    ):
        raise ReviewRequired()


def receipt(db, a):
    row = db.get(
        IdempotencyRecord, dict(**owner(a).model_dump(), operation="refund.mock", key=a.key)
    )
    if not row:
        return None
    r = RefundResult.model_validate_json(row.response)
    refund = db.get(Refund, r.refund_id)
    if (
        not refund
        or r.order_id != a.order_id
        or r.amount != a.amount
        or r.currency != a.currency
        or r.status != "completed"
        or refund.payment_id != a.payment_id
        or refund.amount != r.amount
        or refund.status != "completed"
        or refund.customer_id != a.customer_id
        or refund.tenant_id != a.tenant_id
        or refund.reference != a.id
    ):
        raise WorkflowConflict()
    return r


def locked(db, run, aid):
    w = run.current(db)
    a = find(db, Actor.customer(run.principal), aid, True)
    if w.id != a.workflow_id or w.conversation_id != a.conversation_id:
        raise WorkflowConflict()
    return a


def claim(run, aid):
    with transaction(run.engine, write=True) as db:
        a = locked(db, run, aid)
        if a.status == "PENDING":
            raise WorkflowConflict()
        if a.status == "APPROVED":
            if now() >= a.expires_at:
                transition(db, a, "EXPIRED", "Approval expired before processing")
            else:
                transition(db, a, "EXECUTING", "Rechecking authorization and balance")
        return a


def settle(run, aid):
    with transaction(run.engine, write=True) as db:
        a = locked(db, run, aid)
        if a.status != "EXECUTING":
            raise WorkflowConflict()
        if receipt(db, a):
            return
        try:
            revalidate_approval(db, run, a)
        except DatabaseOperationError:
            raise
        except BusinessError as exc:
            security.audit(
                db,
                "resume.denied",
                a.tenant_id,
                a.requester.removeprefix("user:"),
                "approval",
                a.id,
                reason=type(exc).__name__,
                outcome="denied",
            )
            transition(
                db,
                a,
                "REVALIDATION_FAILED",
                "Authorization, policy or payment evidence changed. Request a new review.",
            )
            return
        if now() >= a.expires_at:
            transition(db, a, "EXPIRED", "Approval expired before settlement")
            return
        if now() >= run.w.deadline:
            transition(db, a, "FAILED", "Execution budget expired before settlement")
            return
        cmd = RefundRequest(
            order_id=a.order_id, amount=a.amount, currency=a.currency, reason=a.reason
        )
        saved = apply_locked(db, run.principal, cmd, a.key, reserve=False, reference=a.id)
        security.audit(
            db,
            "refund.settled",
            a.tenant_id,
            db.get(ApprovalDecision, a.id).reviewer.removeprefix("user:"),
            "refund",
            str(saved.refund_id),
        )


def execute_approval(run, aid):
    a = claim(run, aid)
    if a.status != "EXECUTING":
        return a
    # A lost process between commits leaves a recoverable claim or a durable receipt.
    settle(run, aid)
    with transaction(run.engine, write=True) as db:
        a = locked(db, run, aid)
        if a.status == "EXECUTING":
            saved = receipt(db, a)
            if not saved:
                raise WorkflowConflict()
            a.executed_at = db.get(Refund, saved.refund_id).created_at
            a.refund_id = saved.refund_id
            transition(db, a, "COMPLETED", "Synthetic refund completed")
        return a


def resume_review(engine, actor, aid):
    from src.workflows.runtime import recover

    a = expire_request(engine, actor, aid)
    if a.status == "PENDING":
        with transaction(engine) as db:
            if (
                db.scalar(
                    select(Workflow.status).filter_by(**owner(a).model_dump(), id=a.workflow_id)
                )
                == "waiting"
            ):
                raise WorkflowConflict()
    principal = owner(a)
    if actor.user_id:
        if not a.requester.startswith("user:"):
            # A legacy approval has no authenticated workflow to resume. Expiration
            # may close its financial request without adopting its checkpoint.
            if a.status == "EXPIRED":
                return None
            raise WorkflowConflict()
        principal = principal.model_copy(
            update={
                "user_id": a.requester[5:],
                "session_id": actor.session_id if actor.role == "customer" else None,
            }
        )
    return recover(engine, principal, a.workflow_id)


def decide_and_resume(engine, actor, aid, action, version, reason, *, chat_session=None):
    a = decide(engine, actor, aid, action, version, reason, chat_session=chat_session)
    try:
        resume_review(engine, actor, aid)
    except WorkflowConflict:
        # A concurrent replayer may already own the workflow lease.
        with transaction(engine) as db:
            state = db.scalar(
                select(Workflow.status).filter_by(**owner(a).model_dump(), id=a.workflow_id)
            )
            if state not in {"running", "completed", "blocked"}:
                raise
    with transaction(engine) as db:
        return find(db, actor, aid)
