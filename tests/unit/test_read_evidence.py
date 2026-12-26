"""Read-only routing contracts independent of the holdout evaluation."""

from datetime import timedelta
from types import SimpleNamespace

from src.database.models import now
from src.workflows.hybrid import decide
from src.workflows.planner import rules
from tests.unit.test_hybrid import client, result


def local(message, last=None):
    run = SimpleNamespace(w=SimpleNamespace(settings={}))
    return rules(run, dict(message=message, last_order=last, awaiting=[], history=[]))


def test_evidence_for_billing_and_delivery():
    for text, expected in [
        ("Where is parcel 3761?", ["status"]),
        ("My parcel is lost, order 3761", ["investigate"]),
        ("My bank debited 3761 but checkout was declined", ["reconcile"]),
        ("Status of order 3761 and the card was charged twice", ["status", "reconcile"]),
        ("Check my claim for 3761", ["refund_status"]),
        ("Was my card charged on 3761?", ["payment"]),
        ("How do I reach customer care?", ["policy"]),
    ]:
        assert [t.tool for t in result(text)[0].tasks] == expected
        assert [t.tool for t in local(text).tasks] == expected


def test_supervised_cannot_expand_location_into_investigation():
    run = SimpleNamespace(
        w=SimpleNamespace(settings={}, deadline=now() + timedelta(minutes=1)),
        limits=SimpleNamespace(retries=0),
        spend=lambda *_: None,
    )
    provider = client({"s0": "investigate"}, "supervised")
    plan, meta, _, error = decide(
        run,
        dict(message="Where is parcel 3761?", last_order=None, awaiting=[], history=[]),
        provider,
    )
    assert error == "invalid_plan" and plan.question and not plan.tasks
    assert meta["route"] == "CLARIFICATION"


def test_scoped_cancellation_and_policy_reads():
    uncertain = local("Could I get a refund on another order?", 3761)
    assert uncertain.question and uncertain.tasks[0].order_id is None
    assert [t.tool for t in local("Check status twice for order 3761").tasks] == ["status"]
    plan = result("May I cancel this one?", 3761)[0]
    assert [(t.tool, t.order_id) for t in plan.tasks] == [("cancel", 3761)]
    for text, topic in [
        ("How many days do I have to send my bag back?", "return"),
        ("Which email reaches customer service?", "contact"),
        ("What are your cancellation rules?", "cancel"),
    ]:
        assert result(text)[0].tasks[0].topic == topic
        assert local(text, 3761).tasks[0].topic == topic


def test_external_service_requests_are_human_only():
    for message in [
        "Help prepare taxes",
        "Build a travel plan",
        "Predict the winner",
        "Recover my personal email account",
    ]:
        plan, meta, _, _ = result(message)
        assert meta["route"] == "SAFE_ESCALATION"
        assert [t.tool for t in plan.tasks] == ["escalate"]
    assert result("Show my sales tax invoice for order 3761")[0].tasks[0].tool == "details"
