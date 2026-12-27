"""Persistence, isolation, graph execution and fault injection on both engines."""

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier, Event

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from src.core.config import Identity
from src.core.exceptions import (
    IdempotencyConflictError,
    OrchestrationError,
    ResourceNotFoundError,
    WorkflowConflict,
)
from src.database.models import (
    AuditEvent,
    IdempotencyRecord,
    Message,
    Snapshot,
    SupportTicket,
    Workflow,
    now,
)
from src.database.repositories import Repository
from src.schemas.refund import RefundRequest
from src.workflows import specialists
from src.workflows.checkpoint import ScopedSaver
from src.workflows.runtime import recover, sandbox_refund, turn
from src.workflows.storage import conversation, inspect_run
from src.workflows.types import Limits


def test_restart_pronoun_and_ambiguity(db, owner):
    first = turn(db, owner, "Where is order 1001?")
    sid = first["session_id"]
    db.dispose()
    second = turn(db, owner, "Can I return it?", sid)
    assert "1001" in second["reply"] and "faq.v1.return" in second["reply"]
    assert turn(db, owner, "What about my other order?", sid)["status"] == "clarify"
    db.dispose()
    assert "shipped" in turn(db, owner, "1002", sid)["reply"]
    context = conversation(db, owner, sid)
    assert context["last_order_id"] == 1002 and len(context["messages"]) == 8
    assert context["last_payment_id"] is not None
    assert not context["pending"]


def test_two_orders_execute_concurrently_and_stay_ordered(db, owner, monkeypatch):
    original = specialists.read_task
    barrier = Barrier(2, timeout=12)

    def synchronized(*args):
        barrier.wait()
        return original(*args)

    monkeypatch.setattr(specialists, "read_task", synchronized)
    r = turn(db, owner, "Where is my order 1001 and what is the refund status of order 1002?")
    assert r["status"] == "completed"
    assert [e["order_id"] for e in r["events"]] == [1001, 1002]
    assert "delivered" in r["reply"] and "none recorded" in r["reply"]
    assert r["handoffs"] == 1
    assert conversation(db, owner, r["session_id"])["last_order_id"] is None


def test_product_lookup_parallel_policy_then_eligibility(db, owner):
    r = turn(
        db,
        owner,
        "My headphones arrived damaged. Check whether I am eligible for a refund and explain the return policy.",
    )
    assert r["intents"] == ["details", "eligibility", "policy"]
    assert [e["wave"] for e in r["events"]] == [1, 2, 1]
    assert "79.99" in r["reply"] and "30 days" in r["reply"]
    with Session(db) as s:
        assert not Repository(s, owner).refunds(1001)


def test_missing_order_dispute_then_ticket_replay(db, owner):
    a = turn(
        db,
        owner,
        "I was charged twice for my order. Check my payment history and raise a support ticket if necessary.",
    )
    assert a["status"] == "clarify" and not a["ticket_id"]
    args = (db, owner, "1001", a["session_id"], "continue")
    b = turn(*args)
    assert b == turn(*args)
    assert b["ticket_id"] and "cannot be confirmed" in b["reply"]
    with Session(db) as s:
        t = s.scalars(select(SupportTicket).filter_by(workflow_ref=b["workflow_id"])).one()
        assert t.priority == "high" and "priority" not in (t.details or {}) and t.order_id == 1001
        assert t.details["references"] and t.details["next_action"]
        assert not Repository(s, owner).refunds(1001)


def test_scoped_history_workflow_and_snapshot_access(db, owner, monkeypatch):
    monkeypatch.setenv("RESOLVE_KEEP_FINISHED_CHECKPOINTS", "1")
    a = turn(db, owner, "Track 1001", "same")
    wid = a["workflow_id"]
    for who in (Identity(tenant_id=2, customer_id=1), Identity(tenant_id=1, customer_id=2)):
        for fn, key in [(conversation, "same"), (inspect_run, wid), (recover, wid)]:
            with pytest.raises(ResourceNotFoundError):
                fn(db, who, key)
        other = turn(db, who, "Can I return it?", "same")
        assert other["status"] == "clarify"
    with Session(db) as s:
        assert len(s.scalars(select(Snapshot).filter_by(workflow_id=wid)).all()) == 3


def test_one_concurrent_turn_per_session(db, owner, monkeypatch):
    entered = Event()
    release = Event()
    original = specialists.read_task

    def stall(*args):
        entered.set()
        assert release.wait(15)
        return original(*args)

    monkeypatch.setattr(specialists, "read_task", stall)
    with ThreadPoolExecutor(2) as pool:
        first = pool.submit(turn, db, owner, "Track 1001", "hot")
        try:
            assert entered.wait(15)
            with pytest.raises(WorkflowConflict):
                turn(db, owner, "Track 1002", "hot")
        finally:
            release.set()
        assert first.result()["status"] == "completed"
    assert len(conversation(db, owner, "hot")["messages"]) == 2


def test_partial_result_survives_specialist_outage(db, owner, monkeypatch):
    original = specialists.read_task

    def faulty(run, t, p):
        if t.tool == "payment":
            raise TimeoutError("private")
        return original(run, t, p)

    monkeypatch.setattr(specialists, "read_task", faulty)
    r = turn(db, owner, "Track 1001 and check payment on 1002")
    assert r["status"] == "partial" and r["ticket_id"] and r["retries"] == 2
    assert "delivered" in r["reply"] and "private" not in str(r)
    assert r["counters"]["tools"] == 4


@pytest.mark.parametrize("kind", ["reserve", "settle"])
def test_commit_then_checkpoint_crash(db, owner, monkeypatch, kind):
    original = ScopedSaver.put

    def crash(self, config, checkpoint, metadata, new_versions):
        if any(
            r["task"]["tool"] in {"propose", "settle"}
            for r in checkpoint["channel_values"].get("results", [])
        ):
            raise RuntimeError("simulated process loss")
        return original(self, config, checkpoint, metadata, new_versions)

    monkeypatch.setattr(ScopedSaver, "put", crash)
    with pytest.raises(OrchestrationError):
        if kind == "reserve":
            turn(db, owner, "Full refund order 1001 for damage", request_id="crash")
        else:
            sandbox_refund(db, owner, RefundRequest(order_id=1001, reason="damage"), "crash")
    monkeypatch.setattr(ScopedSaver, "put", original)
    with Session(db) as s, s.begin():
        w = s.scalar(select(Workflow).filter_by(request_id="crash"))
        assert w.status == "interrupted"
        assert s.scalar(select(func.count()).select_from(Snapshot)) > 0
        wid = w.id
        original_calls = w.counters["tools"]
        if kind == "reserve":
            from src.database.models import ApprovalEvent, ApprovalRequest

            aid = s.scalars(select(ApprovalRequest)).one().id
            assert not Repository(s, owner).refunds(1001)
        else:
            receipt = Repository(s, owner).refunds(1001)[0].refund_id
        w.deadline = now() - timedelta(seconds=1)
    db.dispose()
    assert inspect_run(db, owner, wid)["category"] == "execution_failed"
    result = recover(db, owner, wid)
    if kind == "reserve":
        assert result["approval_id"] == aid and result["status"] == "waiting"
        assert recover(db, owner, wid) == result and result["counters"]["tools"] == original_calls
        with Session(db) as s:
            assert s.scalars(select(ApprovalRequest)).one().id == aid
            assert s.scalars(select(ApprovalEvent)).one().status == "PENDING"
            assert not Repository(s, owner).refunds(1001)
            assert str(Repository(s, owner).payment(1001).refunded) == "0.00"
            assert not s.scalar(select(IdempotencyRecord)) and not s.scalar(select(AuditEvent))
        return
    assert result["status"] == "completed" and f"#{receipt}" in result["reply"]
    assert result["counters"]["tools"] == original_calls
    assert recover(db, owner, wid) == result
    with Session(db) as s:
        repo = Repository(s, owner)
        rows = repo.refunds(1001)
        assert len(rows) == 1
        assert str(repo.payment(1001).refunded) == ("79.99" if kind == "settle" else "0.00")
        assert len(s.scalars(select(AuditEvent)).all()) == 1
        assert s.scalars(select(IdempotencyRecord)).one().key == "workflow:" + wid
        assert not s.scalar(select(Snapshot))


def test_persistent_key_does_not_accept_changed_payload(db, owner):
    first = turn(db, owner, "Order 1001", request_id="unique")
    db.dispose()
    assert first == turn(db, owner, "Order 1001", request_id="unique")
    with pytest.raises(IdempotencyConflictError):
        turn(db, owner, "Order 1002", request_id="unique")
    with Session(db) as s:
        assert len(s.scalars(select(Message)).all()) == 2


def test_budget_persists_and_no_new_work_after_expiry(db, owner, monkeypatch):
    original = ScopedSaver.put

    def crash(self, config, checkpoint, metadata, new_versions):
        if checkpoint["channel_values"].get("ready"):
            raise RuntimeError()
        return original(self, config, checkpoint, metadata, new_versions)

    monkeypatch.setattr(ScopedSaver, "put", crash)
    with pytest.raises(OrchestrationError):
        turn(db, owner, "Track 1001", limits=Limits(iterations=1))
    monkeypatch.setattr(ScopedSaver, "put", original)
    with Session(db) as s:
        wid = s.scalar(select(Workflow.id))
    result = recover(db, owner, wid)
    assert result["error"] == "iterations_limit" and result["ticket_id"]
    assert result["counters"] == {"iterations": 1, "wave:0": 1}


def test_ticket_after_interrupted_checkpoint(db, owner, monkeypatch):
    original = ScopedSaver.put

    def crash(self, config, checkpoint, metadata, new_versions):
        if checkpoint["channel_values"].get("ticket_id"):
            raise RuntimeError()
        return original(self, config, checkpoint, metadata, new_versions)

    monkeypatch.setattr(ScopedSaver, "put", crash)
    with pytest.raises(OrchestrationError):
        turn(db, owner, "I need a human")
    monkeypatch.setattr(ScopedSaver, "put", original)
    with Session(db) as s:
        wid = s.scalar(select(Workflow.id))
    result = recover(db, owner, wid)
    with Session(db) as s:
        assert (
            s.scalars(select(SupportTicket).filter_by(workflow_ref=wid)).one().ticket_id
            == result["ticket_id"]
        )


def test_api_history_and_inspection(client):
    r = client.post("/chat", json={"message": "Where is 1001?", "request_id": "r1"}).json()
    assert r["status"] == "completed"
    assert client.get("/v1/conversations/" + r["session_id"]).json()["last_order_id"] == 1001
    assert client.get("/v1/workflows/" + r["workflow_id"]).json()["status"] == "completed"
    assert client.post("/v1/workflows/" + r["workflow_id"] + "/resume").json() == r
    assert (
        client.post("/chat", json={"message": "Order 1004", "request_id": "r1"}).status_code == 409
    )


def test_find_lost_first_response(client):
    assert client.get("/v1/requests/lost").status_code == 404
    first = client.post("/chat", json={"message": "Track 1002", "request_id": "lost"}).json()
    found = client.get("/v1/requests/lost").json()
    assert found == {"workflow_id": first["workflow_id"], "status": "completed"}
    assert client.post("/v1/workflows/" + found["workflow_id"] + "/resume").json() == first


def test_history_bounds_do_not_delete_messages(db, owner, monkeypatch):
    r = turn(db, owner, "Where is order 1001?")
    sid = r["session_id"]
    turn(db, owner, "Can I return it?", sid)
    monkeypatch.setenv("RESOLVE_MAX_HISTORY", "1")
    messages = conversation(db, owner, sid)["messages"]
    assert len(messages) == 2 and messages[0]["content"] == "Can I return it?"
    monkeypatch.setenv("RESOLVE_MAX_CHARS", "64")
    assert sum(len(m["content"]) for m in conversation(db, owner, sid)["messages"]) == 64
    with Session(db) as s:
        assert s.scalar(select(func.count()).select_from(Message)) == 4


def test_interrupted_payment_recovers_original_capture(db, owner, monkeypatch):
    original = ScopedSaver.put

    def crash(self, config, checkpoint, metadata, new_versions):
        if any(r["task"]["tool"] == "pay" for r in checkpoint["channel_values"].get("results", [])):
            raise RuntimeError("payment checkpoint failed")
        return original(self, config, checkpoint, metadata, new_versions)

    monkeypatch.setattr(ScopedSaver, "put", crash)
    with pytest.raises(OrchestrationError):
        turn(db, owner, "Pay for order 1003 using card", request_id="payment")
    monkeypatch.setattr(ScopedSaver, "put", original)
    with Session(db) as s, s.begin():
        w = s.scalar(select(Workflow).filter_by(request_id="payment"))
        wid = w.id
        w.deadline = now() - timedelta(seconds=1)
    db.dispose()
    result = recover(db, owner, wid)
    assert "recorded as paid" in result["reply"]
    assert result["status"] == "completed"
    with Session(db) as s:
        assert s.scalar(select(func.count()).select_from(AuditEvent)) == 1
        assert Repository(s, owner).payment(1003).status == "paid"
        assert s.scalars(select(IdempotencyRecord)).one().operation == "payment.mock"
