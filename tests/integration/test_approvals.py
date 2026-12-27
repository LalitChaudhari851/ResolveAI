from datetime import timedelta
from decimal import Decimal

import pytest
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from src.core.exceptions import OrchestrationError, ResourceNotFoundError, WorkflowConflict
from src.database.models import (
    ApprovalDecision,
    ApprovalEvent,
    AuditEvent,
    IdempotencyRecord,
    Snapshot,
    Workflow,
    now,
)
from src.database.models import ApprovalRequest as A
from src.database.repositories import Repository
from src.schemas.refund import RefundRequest
from src.services import approvals as service
from src.services.approval_policy import Actor, Forbidden
from src.services.approval_queries import detail, expire_due, history, metrics, queue
from src.services.refund_service import simulate_refund
from src.workflows.runtime import recover, turn
from src.workflows.storage import conversation, inspect_run
from src.workflows.types import Limits

staff = Actor(1, "support")
manager = Actor(1, "manager")
customer = Actor(1, "customer", 1)


def propose(db, owner, text="Full refund order 1001"):
    result = turn(db, owner, text)
    assert result["status"] == "waiting" and result["approval_status"] == "PENDING"
    return result["approval_id"]


def approve(db, aid):
    return service.decide(db, staff, aid, "approve", 1, "Reviewed")


def decide(db, aid, actor=staff, action="approve"):
    return service.decide_and_resume(db, actor, aid, action, 1, "Reviewed")


def verify(db, owner, aid, status, amount="0.00"):
    with Session(db) as s:
        a = s.get(A, aid)
        w = s.get(Workflow, a.workflow_id)
        assert a.status == status and w.output["approval_status"] == status
        assert w.status == ("completed" if status == "COMPLETED" else "blocked")
        repo = Repository(s, owner)
        rows = repo.refunds(1001)
        assert repo.payment(1001).refunded == Decimal(amount)
        assert len(rows) == int(amount != "0.00")
        assert len(s.scalars(select(AuditEvent)).all()) == len(rows)
        assert len(s.scalars(select(IdempotencyRecord)).all()) == len(rows)
        assert not s.scalar(select(Snapshot).filter_by(workflow_id=a.workflow_id))
        if status == "COMPLETED":
            assert rows[0].refund_id == a.refund_id == w.output["receipt"]["refund_id"]
            assert s.get(ApprovalDecision, aid).fingerprint == a.fingerprint
            assert s.scalars(select(IdempotencyRecord)).one().key == a.key
    events = history(db, staff, aid)
    assert events[-1].status == status and events[0].previous is None
    assert [e.version for e in events] == list(range(1, len(events) + 1))
    assert all(x.status == y.previous for x, y in zip(events, events[1:]))


def test_durable_wait_restart_and_customer_receipt(db, owner):
    r = turn(db, owner, "Full refund order 1001", request_id="durable")
    aid = r["approval_id"]
    with Session(db) as s:
        a = s.get(A, aid)
        assert s.get(Snapshot, a.checkpoint_id).workflow_id == r["workflow_id"]
        assert not Repository(s, owner).refunds(1001)
    db.dispose()
    assert turn(db, owner, "Full refund order 1001", request_id="durable") == r
    assert recover(db, owner, r["workflow_id"]) == r
    assert "PENDING" in turn(db, owner, "Refund status for 1001", r["session_id"])["reply"]
    assert queue(db, staff, "PENDING").total == 1
    assert detail(db, staff, aid).current_balance == Decimal("79.99")
    result = decide(db, aid)
    db.dispose()
    final = recover(db, owner, result.workflow_id)
    assert final == recover(db, owner, result.workflow_id)
    assert final["reply"] in [
        m["content"] for m in conversation(db, owner, r["session_id"])["messages"]
    ]
    verify(db, owner, aid, "COMPLETED", "79.99")
    assert metrics(db, staff)["values"] == {"USD": Decimal("79.99")}


def test_customer_confirmation_only(db, owner):
    aid = propose(db, owner, "Refund $24.99 for order 1001")
    with pytest.raises(Forbidden):
        approve(db, aid)
    decide(db, aid, customer, "confirm")
    verify(db, owner, aid, "COMPLETED", "24.99")


def test_no_self_approval_or_client_permissions(db, owner):
    aid = propose(db, owner)
    for actor, action in [
        (customer, "confirm"),
        (customer, "approve"),
        (manager, "cancel"),
        (staff, "confirm"),
    ]:
        with pytest.raises(Forbidden):
            decide(db, aid, actor, action)
    assert len(history(db, staff, aid)) == 1
    decide(db, aid, customer, "cancel")
    with pytest.raises(WorkflowConflict):
        approve(db, aid)
    verify(db, owner, aid, "CANCELLED")


def test_manager_threshold(db, owner):
    with Session(db) as s, s.begin():
        order = Repository(s, owner).order(1002)
        order.status = "delivered"
    aid = propose(db, owner, "Full refund order 1002")
    with pytest.raises(Forbidden):
        approve(db, aid)
    assert decide(db, aid, manager).status == "COMPLETED"
    with Session(db) as s:
        assert Repository(s, owner).payment(1002).refunded == Decimal("129.00")


def test_rejection_precludes_replay(db, owner):
    aid = propose(db, owner)
    r = decide(db, aid, staff, "reject")
    assert "Reviewed" in inspect_run(db, owner, r.workflow_id)["result"]["reply"]
    with pytest.raises(WorkflowConflict):
        approve(db, aid)
    assert decide(db, aid, staff, "reject").status == "REJECTED"
    verify(db, owner, aid, "REJECTED")
    assert metrics(db, staff)["rejection_rate"] == 1


def test_scope_before_read_or_decision(db, owner):
    aid = propose(db, owner)
    for actor in [Actor(2, "manager"), Actor(1, "customer", 2)]:
        assert queue(db, actor).total == 0
        for op in [detail, history, service.resume_review, service.expire_request]:
            with pytest.raises(ResourceNotFoundError):
                op(db, actor, aid)
        with pytest.raises(ResourceNotFoundError):
            decide(db, aid, actor)
    assert detail(db, staff, aid).status == "PENDING"


def test_stale_amount_no_substitution(db, owner):
    aid = propose(db, owner, "Refund $70 for order 1001")
    approve(db, aid)
    simulate_refund(
        db, owner, RefundRequest(order_id=1001, amount="49.99", reason="independent"), "independent"
    )
    service.resume_review(db, staff, aid)
    verify(db, owner, aid, "REVALIDATION_FAILED", "49.99")
    assert detail(db, staff, aid).current_balance == Decimal("30.00")


@pytest.mark.parametrize("change", ["order", "policy", "amount", "approval_scope"])
def test_stale_facts_prevent_execution(db, owner, change, monkeypatch):
    aid = propose(db, owner)
    approve(db, aid)
    with Session(db) as s, s.begin():
        if change == "order":
            Repository(s, owner).order(1001).status = "cancelled"
        if change == "policy":
            monkeypatch.setenv("RESOLVE_SUPPORT_THROUGH", "110")
        # Simulate out-of-band database corruption bypassing ORM guards.
        if change == "amount":
            s.execute(update(A).where(A.id == aid).values(amount=Decimal("19.00")))
        if change == "approval_scope":
            s.execute(update(ApprovalDecision).values(role="customer"))
    service.resume_review(db, staff, aid)
    verify(db, owner, aid, "REVALIDATION_FAILED")


def test_proposal_and_history_are_immutable(db, owner):
    aid = propose(db, owner)
    approve(db, aid)
    for model in (A, ApprovalDecision, ApprovalEvent):
        with pytest.raises(ValueError), Session(db) as s, s.begin():
            s.scalar(select(model)).reason = "rewritten"
    with pytest.raises(ValueError), Session(db) as s, s.begin():
        s.delete(s.scalar(select(ApprovalEvent)))
    assert history(db, staff, aid)[-1].reason == "Reviewed"


@pytest.mark.parametrize("approved", [False, True])
def test_expiry_during_pause(db, owner, monkeypatch, approved):
    aid = propose(db, owner)
    if approved:
        approve(db, aid)
    monkeypatch.setattr(service, "now", lambda: now() + timedelta(days=2))
    assert expire_due(db, staff) == 1
    assert expire_due(db, staff) == 0
    verify(db, owner, aid, "EXPIRED")


def test_wait_excluded_from_execution_budget(db, owner):
    r = turn(db, owner, "Full refund order 1001", limits=Limits(seconds=30))
    with Session(db) as s, s.begin():
        w = s.get(Workflow, r["workflow_id"])
        w.deadline -= timedelta(hours=3)
        w.settings = {**w.settings, "paused_at": (now() - timedelta(hours=3)).isoformat()}
    decide(db, r["approval_id"])
    verify(db, owner, r["approval_id"], "COMPLETED", "79.99")


@pytest.mark.parametrize("boundary", ["decision", "claim", "commit", "completion"])
def test_reconciliation_after_interruption(db, owner, monkeypatch, boundary):
    aid = propose(db, owner)
    a = approve(db, aid)
    if boundary != "decision":
        target = "execute_approval" if boundary == "completion" else "settle"
        original = getattr(service, target)

        def crash(*args):
            if boundary != "claim":
                original(*args)
            raise RuntimeError("power loss")

        with monkeypatch.context() as m:
            m.setattr(service, target, crash)
            with pytest.raises(OrchestrationError):
                service.resume_review(db, staff, aid)
        with Session(db) as s:
            assert s.get(A, aid).status == (
                "COMPLETED" if boundary == "completion" else "EXECUTING"
            )
            assert len(Repository(s, owner).refunds(1001)) == int(boundary != "claim")
            assert s.get(Workflow, a.workflow_id).status == "interrupted"
    db.dispose()
    if boundary == "commit":
        monkeypatch.setattr(service, "now", lambda: now() + timedelta(days=2))
    assert service.resume_review(db, staff, aid) == service.resume_review(db, staff, aid)
    verify(db, owner, aid, "COMPLETED", "79.99")


def test_dispute_manual_investigation(db, owner):
    turn(db, owner, "I was charged twice for order 1001")
    aid = propose(db, owner, "Refund $10 for order 1001")
    assert detail(db, staff, aid).level == "investigate"
    for actor in (staff, manager):
        with pytest.raises(Forbidden):
            decide(db, aid, actor)
    decide(db, aid, manager, "reject")
    verify(db, owner, aid, "REJECTED")


def test_claim_reclaimed_after_worker_loss(db, owner):
    from src.workflows.storage import Run, resume

    aid = propose(db, owner)
    a = approve(db, aid)
    abandoned = Run(db, owner, resume(db, owner, a.workflow_id))
    assert service.claim(abandoned, aid).status == "EXECUTING"
    with pytest.raises(WorkflowConflict):
        service.resume_review(db, staff, aid)
    with Session(db) as s, s.begin():
        s.get(Workflow, a.workflow_id).lease_until = now() - timedelta(seconds=1)
    db.dispose()
    service.resume_review(db, staff, aid)
    with pytest.raises(WorkflowConflict):
        service.settle(abandoned, aid)
    verify(db, owner, aid, "COMPLETED", "79.99")
