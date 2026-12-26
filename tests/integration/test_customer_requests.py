import base64
import secrets
from io import BytesIO
from uuid import uuid4

from alembic import command
from alembic.config import Config
from PIL import Image
from sqlalchemy import func, inspect, select
from sqlalchemy.orm import Session

from src.database.models import Order, Payment, Refund, SecurityEvent, SupportTicket, User
from tests.conftest import credentials, signin


def request(client, kind="support", key=None, **fields):
    return client.post(
        "/v1/tickets",
        json={"subject": "Damaged", "body": "Parcel arrived torn", "kind": kind, **fields},
        headers={"Idempotency-Key": key or uuid4().hex},
    )


def test_ticket_open_idempotent_and_scoped(client):
    key = uuid4().hex
    r = request(client, key=key)
    assert r.status_code == 201
    tid = r.json()["ticket_id"]
    assert request(client, key=key).json() == r.json()
    assert request(client, key=key, body="different").status_code == 409
    assert request(client, order_id=1011).status_code == 404
    path = f"/v1/dashboard/inbox/{tid}"
    detail = client.get(path).json()
    assert detail["ticket"]["sla_due_at"] and detail["replies"][0]["body"] == "Parcel arrived torn"
    signin(client, "other")
    assert client.get(path).status_code == 404
    signin(client, "support")
    assert request(client).status_code == 403


def test_damage_evidence_limits_and_access(client):
    stream = BytesIO()
    Image.new("RGB", (9, 9)).save(stream, "PNG")
    photo = base64.b64encode(stream.getvalue() + b"not-metadata").decode()
    for bad in (None, "data:,not-an-image", "aGVsbG8=", base64.b64encode(b"x" * 2097153).decode()):
        assert request(client, "return", order_id=1001, photo=bad).status_code == 422
    assert request(client, "return", order_id=1002, photo=photo).status_code == 409
    assert request(client, "replacement", order_id=1011, photo=photo).status_code == 404
    assert request(client, "return", photo=photo, order_id=1001).status_code == 201
    r = request(client, "replacement", photo=photo, order_id=1001)
    assert r.status_code == 201
    path = f"/v1/tickets/{r.json()['ticket_id']}/photo"
    response = client.get(path)
    assert response.status_code == 200 and b"not-metadata" not in response.content
    assert Image.open(BytesIO(response.content)).format == "JPEG"
    assert "no-store" in response.headers["cache-control"]
    for role in ("support", "manager"):
        signin(client, role)
        assert client.get(path).content == response.content
    for role in ("other", "foreign"):
        signin(client, role)
        assert client.get(path).status_code == 404
    signin(client, "administrator")
    assert client.get(path).status_code == 403


def test_cancel_no_money_and_no_duplicate_audit(client, db):
    def state():
        with Session(db) as s:
            return list(
                s.execute(select(Payment.status, Payment.refunded).order_by(Payment.payment_id))
            ), s.scalar(select(func.count()).select_from(Refund))

    before = state()
    assert client.post("/v1/orders/1001/cancel").status_code == 409
    assert client.post("/v1/orders/1011/cancel").status_code == 404
    path = "/v1/orders/1003/cancel"
    assert client.post(path).json()["status"] == "cancelled"
    assert client.post(path).status_code == 200
    signin(client, "support")
    assert client.post(path).status_code == 403
    with Session(db) as s:
        assert s.get(Order, (1, 1003)).status == "cancelled"
        assert (
            s.scalar(
                select(func.count()).select_from(SecurityEvent).filter_by(kind="order.cancelled")
            )
            == 1
        )
    assert state() == before


def test_admin_profile_password_revoke_and_protected_admin(client, db):
    with Session(db) as s:
        ids = {u.email.split("@")[0]: u.id for u in s.scalars(select(User))}

    def path(role):
        return "/v1/admin/users/" + ids[role]

    token = client.headers["Authorization"]
    body = {"new_password": secrets.token_urlsafe(24)}
    assert client.post(path("other") + "/reset-password", json=body).status_code == 403
    signin(client, "administrator")
    assert client.post(path("administrator") + "/disable").status_code == 403
    assert client.patch(path("administrator"), json={"membership_active": False}).status_code == 403
    assert client.post(path("foreign") + "/reset-password", json=body).status_code == 404
    assert client.patch(path("foreign"), json={"email": "new@resolve.test"}).status_code == 404
    assert client.post(path("customer") + "/reset-password", json=body).status_code == 200
    assert client.get("/v1/auth/me", headers={"Authorization": token}).status_code == 401
    assert client.post("/v1/auth/login", json=credentials("customer")).status_code == 401
    assert client.patch(path("customer"), json={"email": "new@resolve.test"}).status_code == 200
    assert (
        client.post(
            "/v1/auth/login",
            json=dict(email="new@resolve.test", password=body["new_password"], tenant_id=1),
        ).status_code
        == 200
    )
    assert client.post(path("customer") + "/disable").status_code == 200
    with Session(db) as s:
        assert not s.get(User, ids["customer"]).active


def test_new_migrations_roundtrip_on_populated_store(db):
    cfg = Config("alembic.ini")
    with Session(db) as s:
        before = list(
            s.execute(
                select(SupportTicket.ticket_id, SupportTicket.subject).order_by(
                    SupportTicket.ticket_id
                )
            )
        )
        assert before
    with db.begin() as conn:
        cfg.attributes["connection"] = conn
        command.downgrade(cfg, "0005")
        assert "ticket_photos" not in inspect(conn).get_table_names()
        command.upgrade(cfg, "head")
        assert "ticket_photos" in inspect(conn).get_table_names()
        command.check(cfg)
    with Session(db) as s:
        assert (
            list(
                s.execute(
                    select(SupportTicket.ticket_id, SupportTicket.subject).order_by(
                        SupportTicket.ticket_id
                    )
                )
            )
            == before
        )
