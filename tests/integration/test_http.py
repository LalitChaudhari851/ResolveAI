from uuid import uuid4

from sqlalchemy.orm import Session

from src.database.models import ApprovalRequest, Refund
from tests.conftest import signin

URL = "/v1/mock/refunds"
BODY = {"order_id": 1001, "reason": "damaged"}
HEADERS = {"Idempotency-Key": "customer-request-1"}


def test_http_receipt_replay_and_conflict(client, db, monkeypatch):
    assert client.get("/ready").json() == {"status": "ready"}
    first = client.post(URL, json=BODY, headers=HEADERS)
    assert first.status_code == 200
    assert first.json()["status"] == "waiting" and "79.99" in first.json()["reply"]
    aid = first.json()["approval_id"]
    with Session(db) as s:
        assert s.get(ApprovalRequest, aid).status == "PENDING"
        assert not s.query(Refund).filter_by(order_id=1001).count()
    assert first.json() == client.post(URL, json=BODY, headers=HEADERS).json()
    conflict = client.post(URL, json=BODY | {"reason": "different"}, headers=HEADERS)
    assert conflict.status_code == 409
    assert conflict.json()["error"]["category"] == "IdempotencyConflictError"
    signin(client, "support")
    approval = client.post(f"/v1/approvals/{aid}/approve", json=dict(version=1, reason="verified"))
    assert approval.status_code == 200
    with Session(db) as s:
        assert s.get(Refund, approval.json()["refund_id"]).status == "completed"
    signin(client, "customer")
    final = client.post(URL, json=BODY, headers=HEADERS).json()
    assert final["receipt"]["amount"] == "79.99"
    assert final == client.post(URL, json=BODY, headers=HEADERS).json()


def test_no_identity_override_or_raw_error_echo(client):
    for key in ["tenant_id", "customer_id", "payment_id"]:
        response = client.post(URL, json=BODY | {key: "private-value"}, headers=HEADERS)
        assert response.status_code == 422
        assert "private-value" not in response.text
    assert client.post(URL, json=BODY).status_code == 422
    assert client.post(URL, json=BODY, headers={"Idempotency-Key": "bad key"}).status_code == 422
    assert client.post(URL, json=BODY | dict(order_id=9999), headers=HEADERS).status_code == 404
    assert client.post("/chat", json={"message": "test", "customer_id": 1}).status_code == 422


def test_ticket_scope_and_request_ids(client):
    correlation = str(uuid4())
    r = client.get("/v1/tickets", headers={"X-Correlation-ID": correlation})
    assert r.status_code == 200
    assert r.headers["X-Correlation-ID"] == correlation
    assert r.headers["X-Request-ID"]
    assert {1004, 1005}.issubset({row["order_id"] for row in r.json()})
    assert all("customer_id" not in row for row in r.json())
    assert all(row["order_id"] != 1012 for row in r.json())


def test_chat_uses_server_identity_inside_graph(client, monkeypatch):
    import api
    from src import tools

    def probe(*args, **kwargs):
        result = tools.get_order_status(1001)
        return dict(agent="order", reply=result.get("status", "hidden"), trace=[])

    monkeypatch.setattr(api, "run_orchestrator", probe)
    body = {"message": "Look up 1001", "session_id": "same"}
    assert client.post("/chat", json=body).json()["reply"] == "delivered"
    signin(client, "foreign")
    assert client.post("/chat", json=body).json()["reply"] == "hidden"
