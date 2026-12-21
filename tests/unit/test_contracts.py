import json
import logging
from decimal import Decimal
from io import StringIO

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy.orm import Session

import api
from src import tools
from src.agents import order_agent, refund_agent
from src.backend.seed import seed
from src.core.config import Identity
from src.core.exceptions import InvalidRequestError, OwnershipError
from src.database.engine import get_engine
from src.database.models import Base, Money
from src.database.repositories import Repository
from src.logging_config import JsonFormatter
from src.schemas.refund import RefundRequest
from src.services.refund_service import simulate_refund


@pytest.mark.parametrize("amount", ["-1", "0", "1.234", "NaN", "1000000000000.00", 1.23])
def test_refuse_invalid_money(amount):
    with pytest.raises(ValidationError):
        RefundRequest(order_id=1001, reason="damaged", amount=amount)


def test_decimal_binding():
    engine = get_engine("sqlite://")
    assert Money().process_bind_param(Decimal("0.10"), engine.dialect) == 10
    for value in [1.1, Decimal("0.005")]:
        with pytest.raises(ValueError):
            Money().process_bind_param(value, engine.dialect)


def test_context_cannot_be_missing_or_forged():
    with pytest.raises(OwnershipError):
        Repository(Session(), None)
    with pytest.raises(ValidationError):
        Identity(tenant_id=0, customer_id=1)
    with pytest.raises(ValidationError):
        Identity(tenant_id="1", customer_id=1)


def test_seed_size_and_determinism():
    samples = []
    for _ in range(2):
        engine = get_engine("sqlite://")
        Base.metadata.create_all(engine)
        with Session(engine) as s:
            with pytest.raises(ValueError):
                seed(s, tenants=2, customers=1)
            assert seed(s, tenants=1, customers=1, orders=12, random_seed=9)
            repo = Repository(s, Identity(tenant_id=1, customer_id=1))
            samples.append((repo.order(1012).amount, repo.items(1012)[0].name))
        engine.dispose()
    assert samples[0] == samples[1]


def test_invalid_keys_never_create_effect(owner):
    engine = get_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as s:
        seed(s, orders=1)
    for key in ["", "a" * 129, "bad key"]:
        with pytest.raises(InvalidRequestError):
            simulate_refund(engine, owner, RefundRequest(order_id=1001, reason="bad"), key)
    with Session(engine) as s:
        assert not Repository(s, owner).refunds(1001)
    engine.dispose()


def test_agent_tools_never_receive_scope_or_return_recipient(monkeypatch):
    engine = get_engine("sqlite://")
    Base.metadata.create_all(engine)
    monkeypatch.setattr(tools, "_engine", engine)
    with Session(engine) as session:
        seed(session, orders=10)
    assert "customer_name" not in order_agent.get_order_details.invoke({"order_id": 1002})
    assert set(refund_agent.initiate_refund.args) == {"order_id", "reason"}
    assert (
        refund_agent.initiate_refund.invoke({"order_id": 1001, "reason": "wrong"})["status"]
        == "requested"
    )
    engine.dispose()


def test_no_secrets_in_error_or_log(monkeypatch):
    def failure(*a, **kw):
        raise RuntimeError("secret-xyz")

    monkeypatch.setattr(api, "run_orchestrator", failure)
    output = StringIO()
    handler = logging.StreamHandler(output)
    handler.setFormatter(JsonFormatter())
    api.logger.addHandler(handler)
    try:
        with TestClient(api.app, client=("127.0.0.1", 54321)) as client:
            from tests.conftest import signin

            signin(client)
            r = client.post(
                "/chat",
                json={"message": "private-text"},
                headers={"X-Correlation-ID": "private-text"},
            )
    finally:
        api.logger.removeHandler(handler)
    assert r.status_code == 502
    assert "secret-xyz" not in r.text + output.getvalue()
    assert "private-text" not in output.getvalue()
    login_log, log = map(json.loads, output.getvalue().splitlines())
    assert login_log["operation"] == "login" and login_log["success"]
    assert log["request_id"] and log["correlation_id"]
    assert log["operation"] == "chat" and not log["success"]
    assert log["category"] == "OrchestrationError" and log["duration_ms"] >= 0


def test_trace_and_reply_filtering(monkeypatch):
    def result(*args, **kw):
        return dict(
            agent="payment",
            reply="Bearer abc12345",
            trace=[
                dict(
                    agent="payment",
                    tool="get_payment_status",
                    args={"order_id": 1001, "reason": "private"},
                    result={"customer_name": "private", "method": "private", "status": "paid"},
                )
            ],
        )

    monkeypatch.setattr(api, "run_orchestrator", result)
    with TestClient(api.app, client=("127.0.0.1", 54321)) as client:
        from tests.conftest import signin

        signin(client)
        r = client.post("/chat", json={"message": "Check status"})
    assert r.status_code == 200
    assert "private" not in r.text and "abc12345" not in r.text
    assert r.json()["trace"][0]["result"] == {"status": "paid"}


def test_provider_clients_available_offline():
    from langchain_google_genai import ChatGoogleGenerativeAI
    from langchain_groq import ChatGroq

    assert callable(ChatGroq.bind_tools) and callable(ChatGoogleGenerativeAI.bind_tools)
