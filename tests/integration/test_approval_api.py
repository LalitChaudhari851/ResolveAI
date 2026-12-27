from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.orm import Session

from src.database.models import ApprovalDecision
from src.services.approval_policy import Actor
from src.services.approval_queries import history
from tests.conftest import migrate, signin
from tests.integration.test_approvals import verify


def proposal(client, text="Full refund order 1001"):
    return client.post("/chat", json={"message": text}).json()["approval_id"]


URL = "/v1/approvals"
DECISION = {"version": 1, "reason": "Checked supporting records"}


def test_paginated_scoped_review_queue(client, db, owner, monkeypatch):
    aid = proposal(client)
    proposal(client, "Full refund order 1006")
    assert client.get(URL + "?limit=1&status=PENDING").json()["total"] == 2
    assert client.get(URL + "?limit=1&offset=1").json()["items"][0]["id"] == aid
    assert client.get(URL + "?search=1001").json()["total"] == 1
    assert client.get(URL + "?until=2000-01-01T00:00:00Z").json()["total"] == 0
    assert client.get(URL + "?since=2026-01-01").status_code == 422
    assert client.get(URL + "?status=BOGUS").status_code == 422
    assert client.get(URL + "?limit=0").status_code == 422
    assert client.get(URL + "/" + aid).json()["current_balance"] == "79.99"
    assert client.get(URL + "/" + aid + "/history").json()[0]["role"] == "customer"

    signin(client, "foreign")
    assert client.get(URL + "?tenant_id=1").json()["total"] == 0
    assert client.get(URL + "/" + aid).status_code == 404
    assert client.post(URL + "/" + aid + "/approve", json=DECISION).status_code == 404


def test_review_api_permissions_idempotency_and_version(client, db, owner, monkeypatch):
    aid = proposal(client)
    url = URL + "/" + aid
    assert (
        client.post(url + "/approve", json=DECISION, headers={"X-Role": "manager"}).status_code
        == 403
    )
    assert client.post(url + "/confirm", json=DECISION).status_code == 403
    assert client.post(url + "/resume", json={"decision": "approve"}).status_code == 409
    assert client.post(url + "/reject", json=DECISION | {"role": "manager"}).status_code == 422
    signin(client, "support")
    assert client.post("/chat", json={"message": "Refund order 1001"}).status_code == 403
    assert client.post(url + "/reject", json=DECISION | {"reason": " "}).status_code == 422
    assert client.post(url + "/approve", json=DECISION | {"version": 2}).status_code == 409
    first = client.post(url + "/approve", json=DECISION)
    assert first.status_code == 200 and first.json()["status"] == "COMPLETED"
    db.dispose()
    assert first.json() == client.post(url + "/approve", json=DECISION).json()
    assert first.json() == client.post(url + "/resume").json()
    assert client.post(url + "/reject", json=DECISION).status_code == 409
    assert client.post(url + "/approve", json=DECISION | {"reason": "changed"}).status_code == 409
    verify(db, owner, aid, "COMPLETED", "79.99")


def test_demo_access_disabled(client, monkeypatch):
    client.headers.pop("Authorization")
    monkeypatch.delenv("RESOLVE_LOCAL_DEMO")
    assert client.get(URL).status_code == 401
    assert (
        client.post(
            "/v1/mock/refunds",
            json={"order_id": 1001, "reason": "damage"},
            headers={"Idempotency-Key": "safe"},
        ).status_code
        == 401
    )
    monkeypatch.setenv("RESOLVE_LOCAL_DEMO", "1")
    monkeypatch.setenv("RESOLVE_ENV", "production")
    assert client.get(URL).status_code == 401


def test_reviewer_reason_is_redacted(client, db, owner, monkeypatch):
    aid = proposal(client)
    signin(client, "manager")
    r = client.post(
        URL + "/" + aid + "/reject",
        json={"version": 1, "reason": "Missing evidence password=secret-text someone@demo.org"},
    )
    assert r.status_code == 200 and "secret-text" not in r.text and "someone@" not in r.text
    assert "secret-text" not in str(history(db, Actor(1, "manager"), aid))
    with Session(db) as s:
        assert "secret-text" not in s.get(ApprovalDecision, aid).reason


def test_phase_three_data_retained(database):
    cfg = Config("alembic.ini")
    with database.begin() as db:
        cfg.attributes["connection"] = db
        command.upgrade(cfg, "0002")
        db.execute(
            text(
                "INSERT INTO tenants(tenant_id,name,created_at,updated_at) VALUES (55,'kept',CURRENT_TIMESTAMP,CURRENT_TIMESTAMP)"
            )
        )
        db.execute(
            text(
                "INSERT INTO customers(tenant_id,customer_id,name,created_at,updated_at) VALUES (55,1,'demo',CURRENT_TIMESTAMP,CURRENT_TIMESTAMP)"
            )
        )
        db.execute(
            text("""INSERT INTO conversations(id,session_id,tenant_id,customer_id,status,pending,created_at,updated_at)
            VALUES ('saved','original',55,1,'completed','[]',CURRENT_TIMESTAMP,CURRENT_TIMESTAMP)""")
        )
    migrate(database)
    migrate(database, "check")
    with database.connect() as db:
        assert (
            db.scalar(text("SELECT session_id FROM conversations WHERE id='saved'")) == "original"
        )
        assert db.scalar(text("SELECT version_num FROM alembic_version")) == "0008"
