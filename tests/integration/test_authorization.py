"""Scope and role boundaries are checked on the server, independently of navigation."""

import secrets
from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from src.database.models import (
    Membership,
    Message,
    SecurityEvent,
    Snapshot,
    SupportTicket,
    User,
    Workflow,
)
from src.services import security
from src.services.approval_policy import Forbidden
from src.workflows.types import Task
from tests.conftest import credentials, signin
from tests.integration.test_authentication import ME, bearer

USERS = "/v1/admin/users"
EVENTS = "/v1/admin/security-events"


def test_admin_create_edit_suspend_disable_and_revoke(client):
    signin(client, "administrator")
    admin = bearer(signin(client, "administrator"))
    me = client.get(ME).json()
    assert client.patch(USERS + "/" + me["id"], json={"role": "manager"}).status_code == 403
    body = dict(email="staff@resolve.test", password=secrets.token_urlsafe(24), role="support")
    assert client.post(USERS, json=body | {"role": "administrator"}).status_code == 403
    created = client.post(USERS, json=body)
    assert (
        created.status_code == 201 and "hash" not in created.text and "password" not in created.text
    )
    path = USERS + "/" + created.json()["id"]
    assert client.post(USERS, json=body).status_code == 409
    assert (
        client.post(
            USERS, json=body | dict(email="extra@resolve.test", role="customer", customer_id=1)
        ).status_code
        == 409
    )

    def login():
        return client.post("/v1/auth/login", json={k: body[k] for k in ("email", "password")})

    staff = bearer(login().json())
    assert client.get(path + "/sessions").json()
    assert client.delete(path + "/sessions").json() == {"revoked": 1}
    assert client.get(ME, headers=staff).status_code == 401
    staff = bearer(login().json())
    assert client.patch(path, json={"role": "manager"}).json()["role"] == "manager"
    assert client.get(ME, headers=staff).status_code == 401
    assert client.get(ME, headers=bearer(login().json())).json()["role"] == "manager"
    assert client.patch(path, json={"membership_active": False}).status_code == 200
    assert login().status_code == 401
    assert client.patch(path, json={"membership_active": True}).status_code == 200
    assert client.post(path + "/disable").status_code == 200
    assert login().status_code == 401
    assert client.post(path + "/enable").status_code == 200
    assert login().status_code == 200
    kinds = {e["kind"] for e in client.get(EVENTS + "?limit=100", headers=admin).json()}
    assert {
        "account.created",
        "role.changed",
        "membership.changed",
        "sessions.revoked",
        "account.disabled",
        "account.enabled",
        "login.failed",
    } <= kinds


def test_no_implicit_financial_or_staff_access(client):
    who = client.get(ME).json()
    for path in (
        USERS,
        EVENTS,
        "/v1/operations/tickets",
        "/v1/operations/metrics",
        "/v1/operations/audit",
    ):
        assert client.get(path).status_code == 403
    aid = client.post("/chat", json={"message": "Full refund order 1001"}).json()["approval_id"]
    for name in ("support", "manager"):
        signin(client, name)
        assert client.get(USERS).status_code == 403 and client.get(EVENTS).status_code == 403
        assert client.patch(USERS + "/" + who["id"], json={"role": "manager"}).status_code == 403
        assert client.get("/v1/orders").status_code == 403
        assert client.get("/v1/operations/metrics").status_code == (
            200 if name == "manager" else 403
        )
    signin(client, "administrator")
    assert client.patch(USERS + "/" + who["id"], json={"role": "manager"}).status_code == 403
    assert client.get("/v1/approvals").status_code == 403
    assert (
        client.post(
            f"/v1/approvals/{aid}/approve", json=dict(reason="Review", version=1)
        ).status_code
        == 403
    )
    assert client.get("/v1/operations/audit").status_code == 403
    assert client.post("/chat", json={"message": "Refund order 1001"}).status_code == 403


def test_tenant_admin_scope_and_protected_multi_membership(client, db):
    signin(client, "foreign")
    foreign = client.get(ME).json()["id"]
    signin(client, "administrator")
    with Session(db) as s, s.begin():
        user = s.scalar(select(User).filter_by(email="support@resolve.test"))
        uid = user.id
        s.add(Membership(user_id=uid, tenant_id=2, role="manager"))
    assert client.post(USERS + "/" + uid + "/disable").status_code == 403
    assert client.patch(USERS + "/" + uid, json={"membership_active": False}).status_code == 200
    assert client.post("/v1/auth/login", json=credentials("support")).status_code == 401
    tenant2 = client.post("/v1/auth/login", json=credentials("support") | dict(tenant_id=2)).json()
    assert client.get(ME, headers=bearer(tenant2)).json()["role"] == "manager"
    assert foreign not in client.get(USERS + "?tenant_id=2").text
    assert foreign not in client.get(EVENTS).text
    assert client.post(USERS + "/" + foreign + "/disable").status_code == 404
    assert client.delete(USERS + "/" + foreign + "/sessions").status_code == 404
    assert client.get(USERS + "/" + foreign + "/sessions").json() == []
    assert len(client.get(USERS + "?limit=2&offset=1").json()) == 2


def test_owned_history_and_workflow_cannot_be_replayed_by_others(client):
    assert any(o["order_id"] == 1001 for o in client.get("/v1/orders").json())
    reply = client.post("/chat", json=dict(message="Full refund order 1001")).json()
    sid, wid, aid, rid = [
        reply[k] for k in ("session_id", "workflow_id", "approval_id", "request_id")
    ]
    assert sid in client.get("/v1/conversations").json()
    for name in ("other", "foreign"):
        signin(client, name)
        assert client.get("/v1/conversations").json() == []
        assert client.get("/v1/approvals?search=1001").json()["total"] == 0
        for path in (
            f"workflows/{wid}",
            f"conversations/{sid}",
            f"requests/{rid}",
            f"approvals/{aid}/history",
        ):
            assert client.get("/v1/" + path).status_code == 404
        assert client.post(f"/v1/workflows/{wid}/resume").status_code == 404
        assert client.post(f"/v1/approvals/{aid}/resume").status_code == 404
        assert client.post("/chat", json=dict(message="Status?", customer_id=1)).status_code == 422


def test_scoped_ticket_management_and_immutable_audit(client, db):
    with Session(db) as s, s.begin():
        for tenant in (1, 2):
            s.add(
                SupportTicket(
                    tenant_id=tenant, customer_id=1, subject="case" + str(tenant), status="open"
                )
            )
    with Session(db) as s:
        other = s.scalar(select(SupportTicket).filter_by(subject="case2")).ticket_id
    url = "/v1/operations/tickets"
    signin(client, "support")
    visible = client.get(url).json()
    assert not any(r["ticket_id"] == other for r in visible)
    tid = next(r["ticket_id"] for r in visible if r["subject"] == "case1")
    assert client.patch(f"{url}/{other}", json={"status": "closed"}).status_code == 404
    cid = str(uuid4())
    assert (
        client.patch(
            f"{url}/{tid}", json={"status": "closed"}, headers={"X-Correlation-ID": cid}
        ).json()["status"]
        == "closed"
    )
    signin(client, "administrator")
    events = client.get(EVENTS).json()
    assert any(e["kind"] == "ticket.updated" and e["correlation_id"] == cid for e in events)
    assert any(e["kind"] == "permission.denied" for e in events)
    assert client.delete(EVENTS).status_code == 405


def test_live_tools_reject_stale_or_unregistered_authority(client, db, monkeypatch):
    t = signin(client)
    principal = security.customer_identity(security.authenticate(db, t["access_token"]))
    run = SimpleNamespace(principal=principal, engine=db)
    task = Task(tool="status", order_id=1001)
    security.check_tool(run, task)
    with pytest.raises(Forbidden):
        security.check_tool(run, Task(tool="settle", order_id=1001))
    client.post("/v1/auth/logout")
    with pytest.raises(Forbidden):
        security.check_tool(run, task)
    from src import tools

    monkeypatch.setenv("RESOLVE_ENV", "local")
    monkeypatch.setenv("RESOLVE_LOCAL_DEMO", "1")
    with pytest.raises(Forbidden):
        tools.identity()
    from src.schemas.refund import RefundRequest
    from src.services.refund_service import simulate_refund

    with pytest.raises(Forbidden):
        simulate_refund(db, principal, RefundRequest(order_id=1001, reason="Fixture"), "direct")
    with pytest.raises(Forbidden):
        simulate_refund(
            db,
            security.Identity(tenant_id=1, customer_id=1),
            RefundRequest(order_id=1001, reason="Fixture"),
            "direct",
        )
    with tools.tool_scope(db, principal):
        assert "error" in tools.get_order_status(1001)


def test_credentials_do_not_enter_checkpoint_or_history(client, db):
    t = signin(client)
    private = secrets.token_urlsafe(19)
    message = f"Refund order 1001 password={private} {t['access_token']} {t['refresh_token']}"
    r = client.post("/chat", json={"message": message})
    assert r.status_code == 200
    first = r.text
    r = client.post(
        "/chat", json={"message": "Full refund order 1001", "session_id": r.json()["session_id"]}
    )
    assert r.status_code == 200 and r.json()["approval_id"]
    with Session(db) as s:
        w = s.get(Workflow, r.json()["workflow_id"])
        assert "user_id" in w.settings and "session_id" not in w.settings
        rows = list(s.scalars(select(Snapshot).filter_by(workflow_id=w.id)))
        assert rows
        data = (
            first
            + r.text
            + str(vars(w))
            + str([vars(x) for x in rows])
            + str(list(s.scalars(select(Message.body))))
            + str([vars(x) for x in s.scalars(select(SecurityEvent))])
        )
        if any(v in data for v in (private, t["access_token"], t["refresh_token"])):
            pytest.fail("Sensitive value persisted")
