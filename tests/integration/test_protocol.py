"""End-to-end demos use actual stdio and authenticated, isolated sessions."""

import json
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from src.core.exceptions import OrchestrationError
from src.database.models import UserSession, Workflow, now
from src.protocol.client import bridge, close_all
from src.protocol.registry import REGISTRY, ServiceError, execute
from src.services import approvals, security
from src.services.approval_policy import Forbidden
from src.workflows.graph import Runner
from src.workflows.runtime import recover, turn
from tests.conftest import accounts, credentials
from tests.integration.test_approvals import verify


def actor(db, name):
    c = credentials(name)
    result = security.login(db, c["email"], c["password"], c["tenant_id"], "local")
    return security.authenticate(db, result["access_token"])


@pytest.fixture
def live(db, monkeypatch):
    monkeypatch.setenv("RESOLVE_KNOWLEDGE_PROVIDER", "synthetic")
    monkeypatch.setenv("RESOLVE_TOOL_TRANSPORT", "mcp")
    accounts(db)
    try:
        yield security.customer_identity(actor(db, "customer"))
    finally:
        close_all()


def test_demo_reads(db, live):
    client = bridge(db)
    one = turn(db, live, "What is your return policy?")
    assert (
        one["status"] == "completed"
        and "30 days" in one["reply"]
        and "return-t0-v2" in one["reply"]
    )
    assert client.tools == set(REGISTRY) and not client.start()
    trace = one["events"][0]["execution"]
    assert (
        trace["backend"] == "mcp"
        and trace["validation"] == "ok"
        and trace["discovery"] == "verified"
    )
    assert live.session_id not in json.dumps(one) and client.key.hex() not in json.dumps(one)
    for oid, expected in [(1002, False), (1003, True)]:
        decision, _ = client.call(live, "check_cancellation_eligibility", {"order_id": oid})
        assert decision.data.cancellable is expected
    assert "recorded as paid" in turn(db, live, "Pay for order 1003 using card")["reply"]
    paid, _ = client.call(live, "check_cancellation_eligibility", {"order_id": 1003})
    assert paid.data.payment == "paid" and paid.data.cancellable is False
    two = turn(db, live, "My headphones arrived damaged. Can I return them?")
    assert two["status"] == "completed"
    assert all(
        x in two["reply"]
        for x in ("Headphones", "79.99 USD", "eligible", "return-t0-v2", "damage-t0-v2")
    )
    assert {e["tool"] for e in two["events"]} == {"details", "return", "policy"}
    three = turn(
        db, live, "Where is my order and what happens if it arrives damaged?", two["session_id"]
    )
    assert "delivered" in three["reply"] and "photograph" in three["reply"]
    assert {e["tool"] for e in three["events"]} == {"status", "policy"}
    assert {e["wave"] for e in three["events"]} == {1}
    five = turn(db, live, "Show manager approval policy", mode="single")
    assert five["status"] == "blocked" and "Cumulative review" not in json.dumps(five)
    assert five["events"][0]["execution"]["authorization"] == "denied"


def test_demo_approval(db, live):
    first = turn(db, live, "Refund my damaged order.")
    assert first["status"] == "clarify" and not first["approval_id"]
    proposal = turn(db, live, "Full refund order 1001 for damage", first["session_id"])
    assert proposal["status"] == "waiting" and proposal["approval_status"] == "PENDING"
    assert [(e["tool"], e["execution"]["backend"]) for e in proposal["events"]] == [
        ("eligibility", "mcp"),
        ("propose", "direct"),
    ]
    close_all()
    aid = proposal["approval_id"]
    row = approvals.decide_and_resume(
        db, actor(db, "support"), aid, "approve", 1, "Synthetic evidence reviewed"
    )
    assert row.status == "COMPLETED"
    receipt = recover(db, live, proposal["workflow_id"])
    assert receipt["receipt"]["refund_id"] == row.refund_id
    assert recover(db, live, proposal["workflow_id"]) == receipt
    verify(db, live, aid, "COMPLETED", "79.99")


def test_demo_knowledge_failure(db, live, monkeypatch):
    monkeypatch.setenv("RESOLVE_KNOWLEDGE_PROVIDER", "trustrag")
    monkeypatch.setenv("TRUSTRAG_API_KEY", "synthetic-canary")
    result = turn(db, live, "What is your return policy?")
    assert result["status"] == "escalated" and "unavailable" in result["reply"]
    assert "30 days" not in result["reply"] and "synthetic-canary" not in json.dumps(result)
    info = result["events"][0]["execution"]
    assert info["validation"] == "unavailable" and info["provider"] == "trustrag"
    health, _ = bridge(db).call(live, "check_knowledge_health", {})
    assert health.data.healthy is False
    monkeypatch.setenv("RESOLVE_TOOL_TRANSPORT", "direct")
    direct = turn(db, live, "What is your return policy?")
    assert direct["events"][0]["execution"]["failure"] == "unavailable"
    assert direct["events"][0]["execution"]["provider"] == "trustrag"


def test_isolated_parallel_and_revocation(db, live):
    foreign = security.customer_identity(actor(db, "foreign"))
    client = bridge(db)

    def ask(identity):
        return client.call(identity, "get_payment_status", dict(order_id=1001))[0]

    with ThreadPoolExecutor(max_workers=4) as pool:
        rows = list(pool.map(ask, [live, foreign] * 3))
    assert [r.status for r in rows] == ["ok", "denied"] * 3
    assert all(not r.evidence and not r.data.amount for r in rows[1::2])
    direct = execute(db, live, "get_payment_status", {"order_id": 1001}, "a" * 32)
    assert rows[0].data == direct.data and rows[0].evidence == direct.evidence
    with Session(db) as s, s.begin():
        s.get(UserSession, live.session_id).revoked_at = now()
    with pytest.raises(Forbidden):
        ask(live)
    # Exercise worker independently of the parent permission checks.
    with patch("src.protocol.client.authorize", return_value=None):
        assert ask(live).status == "denied"


def test_checkpoint_resume(db, live):
    with (
        patch.object(Runner, "join", side_effect=RuntimeError()),
        pytest.raises(OrchestrationError),
    ):
        turn(db, live, "Shipping policy?", request_id="phase6-interrupt")
    close_all()
    with Session(db) as s:
        wid = s.scalar(select(Workflow.id).filter_by(request_id="phase6-interrupt"))
    recovered = recover(db, live, wid)
    assert recovered["status"] == "completed" and "shipping-t0-v2" in recovered["reply"]
    assert recover(db, live, wid) == recovered


def test_demo_interrupted_process(db, live, monkeypatch):
    import mcp.client.stdio as stdio

    launch = stdio._create_platform_compatible_process
    children = []

    async def capture(*args, **kwargs):
        child = await launch(*args, **kwargs)
        children.append(child)
        return child

    monkeypatch.setattr(stdio, "_create_platform_compatible_process", capture)
    client = bridge(db)
    client.start()
    children[0].kill()
    failed = turn(db, live, "Order status 1001")
    assert failed["status"] == "escalated" and "delivered" not in failed["reply"]
    assert "unavailable" in failed["reply"]
    again = turn(db, live, "Order status 1001")
    assert again["status"] == "completed" and len(children) == 2
    assert "delivered" in again["reply"]
    with pytest.raises(ServiceError, match="timeout"):
        client.call(live, "get_order_status", dict(order_id=1001), timeout=0.000001)
    assert not client.thread.is_alive()
