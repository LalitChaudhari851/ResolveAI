import json

import httpx
import pytest
from pydantic import ValidationError
from sqlalchemy.orm import Session

from src.backend.seed import seed
from src.database.engine import get_engine
from src.database.models import Base
from src.workflows.providers import ChatProvider, MockProvider
from src.workflows.runtime import turn
from src.workflows.types import Limits, Plan, Result, Task, merge_results
from src.workflows.verification import verify


@pytest.fixture(scope="module")
def store(tmp_path_factory):
    path = tmp_path_factory.mktemp("plans") / "test.db"
    engine = get_engine(f"sqlite:///{path.as_posix()}")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        seed(db, orders=20)
    yield engine
    engine.dispose()


@pytest.mark.parametrize(
    "question,intents,fragment",
    [
        ("Where is order 1001?", ["status"], "delivered"),
        ("Track 1002", ["track"], "shipped"),
        ("Show the details for order 1002", ["details"], "USD"),
        ("What is the ETA for order 1002?", ["track"], "carrier ETA"),
        ("What did I buy on 1001?", ["details"], "Headphones"),
        ("Show my order history", ["history"], "Recent orders"),
        ("Investigate my missing parcel 1002", ["investigate"], "ticket"),
        ("Is order 1003 eligible to cancel?", ["cancel"], "before shipment"),
        ("Can I return it?", ["return"], "Which order"),
        ("How long does shipping take?", ["policy"], "faq.v1.shipping"),
        ("Do you ship internationally?", ["policy"], "could not verify"),
        ("Refund status of 1004", ["refund_status"], "requested"),
        ("Replacement for 1006", ["replacement"], "review"),
        ("Payment for 1008", ["payment"], "pending"),
        ("Trace the refund transaction for 1005", ["transactions"], "completed"),
        (
            "Cancel my order 1001 and refund my payment",
            ["cancel", "payment", "eligibility"],
            "No cancellation",
        ),
        ("I need a human", ["escalate"], "ticket"),
        ("Check payment for 1011", ["payment"], "unavailable"),
    ],
)
def test_specialist_outcomes(store, owner, question, intents, fragment):
    result = turn(store, owner, question)
    assert result["intents"] == intents
    assert fragment in result["reply"]
    assert result["counters"].get("models", 0) == 0


def test_one_agent_same_facts_and_safeguards(store, owner):
    text = "Where is 1001 and payment for 1002?"
    a = turn(store, owner, text, mode="single")
    b = turn(store, owner, text, mode="multi")
    assert a["reply"] == b["reply"]
    assert a["handoffs"] == 0 and b["handoffs"] == 1
    assert [e["wave"] for e in a["events"]] == [1, 2]
    assert [e["wave"] for e in b["events"]] == [1, 1]
    assert a["counters"]["tools"] == b["counters"]["tools"] == 2


def test_proposal_not_settlement(store, owner):
    r = turn(store, owner, "Request a partial refund of $12.34 for order 1009")
    assert "requested" in r["reply"] and "12.34 USD" in r["reply"]
    assert "completed" not in r["reply"]
    assert turn(store, owner, "Refund status of 1009")["status"] == "completed"


def test_pay_requires_explicit_method(store, owner):
    lookup = turn(store, owner, "I want to pay for 1003")
    assert "pending" in lookup["reply"]
    r = turn(store, owner, "Pay for order 1003 using paypal")
    assert r["intents"] == ["payment", "pay"]
    assert "recorded as paid" in r["reply"]


def test_duplicate_and_cycle_rejected():
    with pytest.raises(ValidationError):
        Plan(tasks=[Task(tool="status", order_id=1)] * 2)
    with pytest.raises(ValidationError):
        Plan(tasks=[Task(tool="status", order_id=1, after=[0])])
    with pytest.raises(ValueError):
        merge_results([dict(index=1, value=1)], [dict(index=1, value=2)])


def test_conflicting_or_unsupported_financial_answers():
    t = Task(tool="propose", order_id=1001, amount="10.00")
    r = Result(
        index=0,
        task=t,
        agent="refund",
        status="ok",
        data=dict(
            order_id=1001,
            status="requested",
            success=True,
            refund_id=4,
            amount="10.00",
            currency="USD",
        ),
        evidence=["refund.4"],
    )
    with pytest.raises(ValueError):
        verify([t], [r], "Refund completed")
    with pytest.raises(ValueError):
        verify([t], [])
    with pytest.raises(ValueError):
        verify([t], [r.model_copy(update={"evidence": []})])
    for key, value in [("status", "completed"), ("amount", "1.00"), ("order_id", 1002)]:
        with pytest.raises(ValueError):
            verify([t], [r.model_copy(update={"data": r.data | {key: value}})])


@pytest.mark.parametrize(
    "raw,category",
    [
        ("bogus", "invalid_output"),
        ('{"tasks":[{"tool":"settle","order_id":1001}]}', "invalid_output"),
        ('{"tasks":[{"tool":"status","order_id":1002}]}', "invalid_plan"),
        ('{"tasks":[{"tool":"status","order_id":1001,"tenant_id":2}]}', "invalid_output"),
        (TimeoutError(), "timeout"),
        (RuntimeError("secret"), "unavailable"),
    ],
)
def test_provider_refusal_and_failure(store, owner, raw, category):
    result = turn(
        store,
        owner,
        "Check 1001",
        force_model=True,
        providers=[MockProvider(raw)],
        limits=Limits(retries=0),
    )
    assert result["ticket_id"] and result["error"] == category
    assert result["counters"]["models"] == 1 and "secret" not in str(result)


def test_model_retry_and_fallback(store, owner):
    r = turn(
        store,
        owner,
        "Check 1001",
        force_model=True,
        providers=[
            MockProvider(TimeoutError()),
            MockProvider('{"tasks":[{"tool":"status","order_id":1001}]}'),
        ],
    )
    assert r["retries"] == 1 and "delivered" in r["reply"]
    assert r["model"]["attempts"] == 2


def test_model_and_tool_limits(store, owner):
    r = turn(store, owner, "Unknown", limits=Limits(models=0))
    assert r["error"] == "models_limit"
    r = turn(store, owner, "Track 1001", limits=Limits(tools=0))
    assert r["error"] == "tools_limit" and r["ticket_id"]


def test_secrets_removed_before_persistence(store, owner):
    from src.workflows.storage import conversation

    # Keep the random conversation UUID from containing the synthetic CVV marker.
    r = turn(
        store,
        owner,
        "Order 1001 password=hide-me token=hide-me CVV 999 test@example.net",
        session_id="privacy-probe",
    )
    persisted = str(conversation(store, owner, r["session_id"]))
    assert all(s not in persisted for s in ["hide-me", "999", "test@example.net"])


def test_provider_http_contract_and_quota(monkeypatch, store, owner):
    monkeypatch.setenv("GROQ_MODEL", "local-contract")
    monkeypatch.setenv("GROQ_API_KEY", "fake")
    replies = [
        httpx.Response(429),
        httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "tool_calls": [
                                {
                                    "function": {
                                        "name": "plan_reads",
                                        "arguments": json.dumps(
                                            {"tasks": [{"tool": "status", "order_id": 1001}]}
                                        ),
                                    }
                                }
                            ]
                        }
                    }
                ],
                "usage": {"prompt_tokens": 4, "completion_tokens": 6, "total_tokens": 10},
            },
        ),
    ]
    monkeypatch.setattr(httpx.Client, "post", lambda *a, **kw: replies.pop(0))
    r = turn(store, owner, "Check 1001", force_model=True, providers=[ChatProvider("groq")])
    assert r["usage"]["total_tokens"] == 10 and r["retries"] == 1 and "delivered" in r["reply"]


def test_missing_credentials_and_unsupported_ollama_call(monkeypatch, store, owner):
    monkeypatch.setenv("GROQ_MODEL", "test")
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    r = turn(store, owner, "Unknown", providers=[ChatProvider("groq")], limits=Limits(retries=0))
    assert r["error"] == "missing_credentials"
    monkeypatch.setenv("OLLAMA_MODEL", "test")
    monkeypatch.setattr(
        httpx.Client,
        "post",
        lambda *a, **kw: httpx.Response(
            200,
            json={"choices": [{"message": {"tool_calls": [{"function": {"name": "arbitrary"}}]}}]},
        ),
    )
    r = turn(store, owner, "Unknown", providers=[ChatProvider("ollama")])
    assert r["error"] == "unsupported_tool"


def test_policy_injection_point(store, owner):
    class Policy:
        def lookup(self, topic, principal):
            assert principal == owner and topic == "return"
            return ("approved.2", "Reviewed policy")

    r = turn(store, owner, "Explain the return policy", policies=Policy())
    assert "Reviewed policy [approved.2]" in r["reply"]


def test_number_without_operation_clarifies(store, owner):
    r = turn(store, owner, "Check 1009")
    assert r["status"] == "clarify" and not r["ticket_id"]
    assert not r["counters"]


def test_non_delivery_overrides_payment_keyword(store, owner):
    r = turn(store, owner, "I paid but never got my order, where is it?")
    assert r["intents"] == ["investigate"] and r["status"] == "clarify"


@pytest.mark.parametrize(
    "text",
    [
        "Refund of 12.301 USD for order 1001",
        "Refund $1.2.3 for order 1001",
        "Request a full refund of $10 for order 1001",
    ],
)
def test_ambiguous_amount_never_creates_a_proposal(store, owner, text):
    result = turn(store, owner, text)
    assert result["status"] == "clarify"
    assert "propose" not in result["intents"] and not result["counters"]


def test_partial_refund_without_amount_does_not_default_to_full(store, owner):
    r = turn(store, owner, "Request a partial refund for order 1001")
    assert r["status"] == "clarify" and "amount" in r["reply"]
    assert not r["events"] and not r["approval_id"] and not r["receipt"]
