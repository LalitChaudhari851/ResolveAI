"""Financial evidence is rechecked after a durable, authenticated decision."""

from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from decimal import Decimal
from threading import Barrier
from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from src.database.models import Order, Payment, Refund, SecurityEvent, now
from src.services import approvals, security
from tests.conftest import signin
from tests.integration.test_approval_api import DECISION, proposal
from tests.integration.test_approvals import verify

BASE = "/v1/approvals/"
ADMIN = "/v1/admin/users/"


@pytest.fixture
def large(db):
    fields = dict(
        tenant_id=1, customer_id=1, order_id=2001, currency="USD", amount=Decimal("150.00")
    )
    with Session(db) as s, s.begin():
        s.add(Order(**fields, recipient="Sample", order_date=date.today(), status="delivered"))
        s.flush()
        s.add(Payment(**fields, reference="sample", method="card", status="paid"))


def partial(client, amount):
    r = client.post(
        "/v1/mock/refunds",
        headers={"Idempotency-Key": uuid4().hex},
        json=dict(order_id=2001, amount=amount, reason="Requested return"),
    )
    assert r.status_code == 200 and r.json()["approval_status"] == "PENDING"
    return BASE + r.json()["approval_id"]


def decision(client, path, action):
    r = client.post(path + "/" + action, json=DECISION)
    assert r.status_code == 200
    return r.json()["status"]


def test_cumulative_completed_effects_and_tiers(large, client, db):
    first = partial(client, "20")
    assert decision(client, first, "confirm") == "COMPLETED"
    next_request = partial(client, "15")
    assert client.post(next_request + "/confirm", json=DECISION).status_code == 403
    signin(client, "support")
    assert decision(client, next_request, "approve") == "COMPLETED"
    signin(client)
    last = partial(client, "70")
    assert client.get(last).json()["level"] == "manager"
    signin(client, "support")
    assert client.post(last + "/approve", json=DECISION).status_code == 403
    signin(client, "manager")
    assert decision(client, last, "approve") == "COMPLETED"
    assert client.get("/v1/operations/metrics").json()["completed"] == 3
    with Session(db) as s:
        assert s.scalar(select(Payment).filter_by(order_id=2001)).refunded == Decimal("105")
        assert len(list(s.scalars(select(Refund).filter_by(order_id=2001)))) == 3
        assert len(list(s.scalars(select(SecurityEvent).filter_by(kind="refund.settled")))) == 3


def test_pending_reprices_prior_grant_and_requires_new_request(large, client, db):
    a = partial(client, "60")
    b = partial(client, "50")
    assert client.get(a).json()["level"] == "support"
    assert client.get(b).json()["level"] == "manager"
    signin(client, "support")
    assert decision(client, a, "approve") == "REVALIDATION_FAILED"
    with Session(db) as s:
        assert s.scalar(select(Payment).filter_by(order_id=2001)).refunded == 0


def test_cancelled_expired_rejected_do_not_count(large, client, db, monkeypatch):
    a = partial(client, "40")
    assert decision(client, a, "cancel") == "CANCELLED"
    b = partial(client, "41")
    signin(client, "support")
    assert decision(client, b, "reject") == "REJECTED"
    signin(client)
    c = partial(client, "42")
    with monkeypatch.context() as clock:
        clock.setattr(approvals, "now", lambda: now() + timedelta(days=2))
        assert client.post(c + "/resume").json()["status"] == "EXPIRED"
    assert client.get(partial(client, "10")).json()["level"] == "customer"


def test_alternative_policy_counts_approved_even_before_settlement(large, client, db, monkeypatch):
    monkeypatch.setenv("RESOLVE_CUMULATIVE_POLICY", "confirmed")
    a = partial(client, "60")
    assert client.get(partial(client, "55")).json()["level"] == "support"
    reviewer = security.authenticate(db, signin(client, "support")["access_token"])
    approvals.decide(db, reviewer, a.split("/")[-1], "approve", 1, "Reviewed")
    signin(client)
    assert client.get(partial(client, "50")).json()["level"] == "manager"


@pytest.mark.parametrize("change", ["suspend_reviewer", "disable_customer", "change_role"])
def test_authority_lost_before_execution(client, db, owner, change):
    uid = client.get("/v1/auth/me").json()["id"]
    aid = proposal(client)
    actor = security.authenticate(db, signin(client, "support")["access_token"])
    approvals.decide(db, actor, aid, "approve", 1, "Checked")
    signin(client, "administrator")
    if change == "disable_customer":
        r = client.post(ADMIN + uid + "/disable")
        signin(client, "support")
    else:
        r = client.patch(
            ADMIN + actor.user_id,
            json={"role": "manager"} if change == "change_role" else {"membership_active": False},
        )
        signin(client)
    assert r.status_code == 200
    result = client.post(BASE + aid + "/resume")
    assert result.status_code == 200 and result.json()["status"] == "REVALIDATION_FAILED"
    verify(db, owner, aid, "REVALIDATION_FAILED")
    with Session(db) as s:
        assert s.scalar(
            select(SecurityEvent).filter_by(kind="resume.denied", resource_id=aid, outcome="denied")
        )


def test_committed_effect_survives_reviewer_disablement(client, db, owner, monkeypatch):
    aid = proposal(client)
    signin(client, "support")
    uid = client.get("/v1/auth/me").json()["id"]
    settle = approvals.settle

    def crash(*args):
        settle(*args)
        raise RuntimeError("Simulated loss after commit")

    with monkeypatch.context() as m:
        m.setattr(approvals, "settle", crash)
        assert client.post(BASE + aid + "/approve", json=DECISION).status_code == 502
    signin(client, "administrator")
    assert client.post(ADMIN + uid + "/disable").status_code == 200
    db.dispose()
    signin(client)
    assert client.post(BASE + aid + "/resume").json()["status"] == "COMPLETED"
    verify(db, owner, aid, "COMPLETED", "79.99")


def test_racing_authenticated_reviewers_one_decision(client, db, owner):
    aid = proposal(client)
    actors = [
        security.authenticate(db, signin(client, name)["access_token"])
        for name in ("support", "manager")
    ]
    barrier = Barrier(2)

    def apply(actor):
        from src.core.exceptions import WorkflowConflict

        barrier.wait(timeout=10)
        try:
            approvals.decide_and_resume(db, actor, aid, "approve", 1, "Checked")
            return True
        except WorkflowConflict:
            return False

    with ThreadPoolExecutor(2) as pool:
        assert sum(pool.map(apply, actors)) == 1
    verify(db, owner, aid, "COMPLETED", "79.99")
