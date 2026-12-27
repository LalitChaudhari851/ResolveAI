"""Each contender obtains independent SQLAlchemy transactions through the bounded pool."""

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from src.core.exceptions import WorkflowConflict
from src.database.models import ApprovalDecision, ApprovalEvent, AuditEvent, Workflow, now
from src.database.models import ApprovalRequest as A
from src.database.repositories import Repository
from src.services import approvals as service
from src.workflows.runtime import turn
from tests.integration.test_approvals import approve, customer, manager, propose, staff, verify

pytestmark = pytest.mark.concurrency


def race(calls):
    gate = Barrier(len(calls), timeout=90)

    def contender(call):
        gate.wait()
        try:
            return call()
        except WorkflowConflict:
            return None

    with ThreadPoolExecutor(len(calls)) as pool:
        return list(pool.map(contender, calls))


def test_hundred_approval_submissions(db, owner):
    aid = propose(db, owner)
    results = race([lambda: approve(db, aid)] * 100)
    assert all(item.status == "APPROVED" for item in results)
    with Session(db) as s:
        assert s.scalars(select(ApprovalDecision)).one().approval_id == aid
        assert len(s.scalars(select(ApprovalEvent)).all()) == 2
    service.resume_review(db, staff, aid)
    verify(db, owner, aid, "COMPLETED", "79.99")


@pytest.mark.parametrize("opponent", ["reject", "cancel", "expire", "approve"])
def test_competing_decisions(db, owner, opponent, monkeypatch):
    aid = propose(db, owner)

    def challenge():
        if opponent == "expire":
            return service.expire_request(db, manager, aid)
        return service.decide(
            db,
            customer if opponent == "cancel" else manager,
            aid,
            opponent,
            1,
            "Different reviewer",
        )

    if opponent == "expire":
        monkeypatch.setattr(service, "now", lambda: now() + timedelta(days=2))
    results = race([lambda: approve(db, aid), challenge])
    with Session(db) as s:
        a = s.get(A, aid)
        assert a.version == 2 and len(s.scalars(select(ApprovalEvent)).all()) == 2
        if opponent == "expire":
            assert a.status == "EXPIRED" and not s.get(ApprovalDecision, aid)
        else:
            assert sum(r is not None for r in results) == 1
            assert s.get(ApprovalDecision, aid).action in {"approve", opponent}
    service.resume_review(db, staff, aid)
    success = a.status == "APPROVED"
    verify(db, owner, aid, "COMPLETED" if success else a.status, "79.99" if success else "0.00")


def test_resume_race(db, owner):
    aid = propose(db, owner)
    approve(db, aid)
    results = race([lambda: service.resume_review(db, staff, aid)] * 10)
    assert any(results)
    assert len({r["receipt"]["refund_id"] for r in results if r}) == 1
    verify(db, owner, aid, "COMPLETED", "79.99")


def test_multiple_proposals_one_active_amount(db, owner):
    results = race([lambda: turn(db, owner, "Full refund order 1001")] * 4)
    assert sum(bool(r["approval_id"]) for r in results) == 1
    with Session(db) as s:
        assert s.scalars(select(A)).one().status == "PENDING"
        assert not Repository(s, owner).refunds(1001)


def test_competing_partial_approvals(db, owner):
    aids = [propose(db, owner, f"Refund ${amount} for order 1001") for amount in (45, 50)]
    for aid in aids:
        approve(db, aid)
    results = race([lambda aid=aid: service.resume_review(db, staff, aid) for aid in aids])
    assert {r["approval_status"] for r in results} == {"COMPLETED", "REVALIDATION_FAILED"}
    with Session(db) as s:
        repo = Repository(s, owner)
        refunds = repo.refunds(1001)
        assert len(refunds) == 1 and refunds[0].amount in {45, 50}
        assert repo.payment(1001).refunded == refunds[0].amount
        assert len(s.scalars(select(AuditEvent)).all()) == 1
        assert {w.status for w in s.scalars(select(Workflow))} == {"completed", "blocked"}
