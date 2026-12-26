"""Phase 1: migration 0005, ticket messaging, SLA, assignment, isolation, and login errors."""

from datetime import UTC, datetime, timedelta

import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

import api
from src.core.config import SLA_HOURS, default_sla_due
from src.database.models import (
    SecurityEvent,
    SupportTicket,
    TicketMessage,
    UTCDateTime,
    now,
)
from src.services.approvals import suspicious
from src.services.security import provision
from tests.conftest import ROOT, accounts, credentials, signin


def _alembic_to(engine, revision):
    cfg = Config(str(ROOT / "alembic.ini"))
    with engine.begin() as conn:
        cfg.attributes["connection"] = conn
        if revision in ("head", "0005", "0004"):
            if revision == "0004":
                try:
                    command.downgrade(cfg, "0004")
                except Exception:
                    command.upgrade(cfg, "0004")
            else:
                command.upgrade(cfg, revision)


def test_migration_0005_backfill_and_downgrade(database):
    cfg = Config(str(ROOT / "alembic.ini"))
    with database.begin() as conn:
        cfg.attributes["connection"] = conn
        command.upgrade(cfg, "0004")

    t_open_high = datetime(2026, 6, 1, 10, 0, tzinfo=UTC)
    t_open_norm = datetime(2026, 6, 2, 12, 0, tzinfo=UTC)
    t_open_none = datetime(2026, 6, 3, 8, 0, tzinfo=UTC)
    t_closed = datetime(2026, 6, 4, 9, 0, tzinfo=UTC)

    with database.begin() as conn:
        conn.execute(
            sa.table(
                "tenants",
                sa.column("tenant_id"),
                sa.column("name"),
                sa.column("created_at", UTCDateTime()),
                sa.column("updated_at", UTCDateTime()),
            ).insert(),
            {"tenant_id": 1, "name": "T1", "created_at": t_open_high, "updated_at": t_open_high},
        )
        conn.execute(
            sa.table(
                "customers",
                sa.column("tenant_id"),
                sa.column("customer_id"),
                sa.column("name"),
                sa.column("created_at", UTCDateTime()),
                sa.column("updated_at", UTCDateTime()),
            ).insert(),
            {"tenant_id": 1, "customer_id": 1, "name": "C1", "created_at": t_open_high, "updated_at": t_open_high},
        )
        tickets = sa.table(
            "support_tickets",
            sa.column("ticket_id"),
            sa.column("tenant_id"),
            sa.column("customer_id"),
            sa.column("subject"),
            sa.column("status"),
            sa.column("details", sa.JSON),
            sa.column("created_at", UTCDateTime()),
            sa.column("updated_at", UTCDateTime()),
        )
        conn.execute(
            tickets.insert(),
            [
                {"ticket_id": 1, "tenant_id": 1, "customer_id": 1, "subject": "High open", "status": "open", "details": {"priority": "high", "reason": "dup"}, "created_at": t_open_high, "updated_at": t_open_high},
                {"ticket_id": 2, "tenant_id": 1, "customer_id": 1, "subject": "Normal open", "status": "open", "details": {"priority": "normal"}, "created_at": t_open_norm, "updated_at": t_open_norm},
                {"ticket_id": 3, "tenant_id": 1, "customer_id": 1, "subject": "No details open", "status": "open", "details": None, "created_at": t_open_none, "updated_at": t_open_none},
                {"ticket_id": 4, "tenant_id": 1, "customer_id": 1, "subject": "Closed urgent", "status": "closed", "details": {"priority": "urgent"}, "created_at": t_closed, "updated_at": t_closed},
            ],
        )

    with database.begin() as conn:
        cfg.attributes["connection"] = conn
        command.upgrade(cfg, "0005")

    with Session(database) as s:
        by_id = {t.ticket_id: t for t in s.scalars(select(SupportTicket)).all()}
        assert by_id[1].priority == "high"
        assert by_id[1].details == {"reason": "dup"}
        assert by_id[1].sla_due_at == default_sla_due("high", t_open_high)
        assert by_id[1].sla_manual is False
        assert by_id[1].first_response_at is None
        assert by_id[1].assignee_id is None

        assert by_id[2].priority == "normal"
        assert "priority" not in (by_id[2].details or {})
        assert by_id[2].sla_due_at == default_sla_due("normal", t_open_norm)

        assert by_id[3].priority == "normal"
        assert by_id[3].sla_due_at == default_sla_due("normal", t_open_none)

        assert by_id[4].priority == "urgent"
        assert by_id[4].sla_due_at is None

    with database.begin() as conn:
        cfg.attributes["connection"] = conn
        command.downgrade(cfg, "0004")

    insp = sa.inspect(database)
    assert "ticket_messages" not in insp.get_table_names()
    cols = {c["name"] for c in insp.get_columns("support_tickets")}
    assert "priority" not in cols and "sla_due_at" not in cols and "assignee_id" not in cols

    with database.connect() as conn:
        raw = {
            r.ticket_id: r.details
            for r in conn.execute(
                sa.text("SELECT ticket_id, details FROM support_tickets")
            ).all()
        }
        import json

        def parse(v):
            return json.loads(v) if isinstance(v, str) else v

        assert parse(raw[1])["priority"] == "high"
        assert parse(raw[1])["reason"] == "dup"
        assert parse(raw[4])["priority"] == "high"

    with database.begin() as conn:
        cfg.attributes["connection"] = conn
        command.upgrade(cfg, "head")
    assert "ticket_messages" in sa.inspect(database).get_table_names()


def test_ticket_messages_sla_assignment_isolation_and_audit(db, caplog):
    api.app.dependency_overrides[api.default_engine] = lambda: db
    accounts(db)
    created = now() - timedelta(hours=10)
    with Session(db) as s, s.begin():
        t = SupportTicket(
            tenant_id=1,
            customer_id=1,
            order_id=1001,
            subject="Need help with damaged box",
            status="open",
            priority="normal",
            sla_due_at=default_sla_due("normal", created),
            created_at=created,
            updated_at=created,
        )
        s.add(t)
        s.flush()
        tid = t.ticket_id

        # Second tenant user cannot be assigned to tenant 1 ticket
        foreign_staff = provision(
            s, "foreign_support@resolve.test", "UniquePassphrase!987654", 2, "support"
        )
        foreign_staff_id = foreign_staff.id

        # Deactivated support user in tenant 1 cannot be assigned
        inactive_staff = provision(
            s, "inactive_support@resolve.test", "UniquePassphrase!123456", 1, "support"
        )
        inactive_staff.active = False
        inactive_staff_id = inactive_staff.id

    def as_role(name):
        c = TestClient(api.app, client=("127.0.0.1", 54321))
        signin(c, name)
        return c

    cust = as_role("customer")
    other = as_role("other")
    foreign = as_role("foreign")
    sup = as_role("support")
    mgr = as_role("manager")
    adm = as_role("administrator")

    try:
        # Staff directory only returns active support/manager in tenant 1
        staff_list = sup.get("/v1/operations/staff")
        assert staff_list.status_code == 200
        staff_emails = {m["email"] for m in staff_list.json()}
        assert staff_emails == {"support@resolve.test", "manager@resolve.test"}
        support_id = next(m["id"] for m in staff_list.json() if m["email"] == "support@resolve.test")

        # Customer cannot access staff list, unassigned filter, or assignee filter
        assert cust.get("/v1/operations/staff").status_code == 403
        assert cust.get("/v1/dashboard/inbox?status=unassigned").status_code == 403
        assert cust.get("/v1/dashboard/inbox?assignee=me").status_code == 403
        assert adm.get(f"/v1/tickets/{tid}/messages").status_code == 403

        # Reject invalid assignees (cross-tenant, inactive, customer, administrator)
        cust_me = cust.get("/v1/auth/me").json()["id"]
        adm_me = adm.get("/v1/auth/me").json()["id"]
        for bad_id in (foreign_staff_id, inactive_staff_id, cust_me, adm_me):
            assert (
                sup.patch(f"/v1/operations/tickets/{tid}", json={"assignee_id": bad_id}).status_code
                == 422
            )

        # Valid assignment + urgent priority recomputes SLA from created_at + 4h
        r = sup.patch(
            f"/v1/operations/tickets/{tid}",
            json={"assignee_id": support_id, "priority": "urgent"},
        )
        assert r.status_code == 200
        data = r.json()
        assert data["assignee_id"] == support_id
        assert data["assignee_email"] == "support@resolve.test"
        assert data["priority"] == "urgent"
        assert data["sla_manual"] is False
        assert data["overdue"] is True  # created 10h ago, urgent SLA is 4h
        assert (
            datetime.fromisoformat(data["sla_due_at"])
            == default_sla_due("urgent", created)
        )

        # Verify approvals.suspicious recognizes urgent priority column
        from src.core.config import Identity
        from src.database.repositories import Repository

        with Session(db) as s:
            assert suspicious(s, Repository(s, Identity(tenant_id=1, customer_id=1)), 1001, "damaged") is True

        # Manual SLA due date wins over subsequent priority changes
        manual_due = (now() + timedelta(hours=36)).replace(microsecond=0)
        r = sup.patch(
            f"/v1/operations/tickets/{tid}",
            json={"sla_due_at": manual_due.isoformat()},
        )
        assert r.status_code == 200
        assert r.json()["sla_manual"] is True
        assert r.json()["overdue"] is False

        r = sup.patch(f"/v1/operations/tickets/{tid}", json={"priority": "normal"})
        assert r.status_code == 200
        assert r.json()["priority"] == "normal"
        assert r.json()["sla_manual"] is True
        assert datetime.fromisoformat(r.json()["sla_due_at"]) == manual_due

        # Clearing manual SLA restores default (normal = 72h from created_at)
        r = sup.patch(f"/v1/operations/tickets/{tid}", json={"sla_due_at": None})
        assert r.status_code == 200
        assert r.json()["sla_manual"] is False
        assert datetime.fromisoformat(r.json()["sla_due_at"]) == default_sla_due("normal", created)

        # Staff posts internal note -> must NOT set first_response_at and must NEVER leak
        secret_note = "SECRET-INTERNAL-NOTE-98765"
        r = sup.post(
            f"/v1/tickets/{tid}/messages",
            json={"body": secret_note, "visibility": "internal"},
        )
        assert r.status_code == 201
        assert r.json()["visibility"] == "internal"
        assert sup.get("/v1/operations/tickets").json()[0]["first_response_at"] is None

        # Customer rejected if trying to post internal note
        assert (
            cust.post(
                f"/v1/tickets/{tid}/messages",
                json={"body": "trying internal", "visibility": "internal"},
            ).status_code
            == 403
        )

        # Cross-owner & cross-tenant rejected (404)
        for intrude in (other, foreign):
            assert intrude.get(f"/v1/tickets/{tid}/messages").status_code == 404
            assert (
                intrude.post(
                    f"/v1/tickets/{tid}/messages", json={"body": "hi", "visibility": "public"}
                ).status_code
                == 404
            )
            assert intrude.get(f"/v1/dashboard/inbox/{tid}").status_code == 404

        # Start an AI chat and verify internal note never appears in any customer API or chat
        chat_resp = cust.post("/chat", json={"message": "Where is my order 1001?"})
        assert chat_resp.status_code == 200
        sid = chat_resp.json()["session_id"]

        for payload in (
            cust.get(f"/v1/tickets/{tid}/messages").json(),
            cust.get("/v1/dashboard/inbox").json(),
            cust.get(f"/v1/dashboard/inbox/{tid}").json(),
            cust.get(f"/v1/conversations/{sid}").json(),
            cust.get(f"/v1/dashboard/threads/{sid}").json(),
            chat_resp.json(),
        ):
            assert secret_note not in str(payload)

        # Customer inbox must not leak internal message count or staff email
        cust_row = cust.get("/v1/dashboard/inbox").json()[0]
        assert cust_row["message_count"] == 0
        assert cust_row["assignee_email"] is None
        assert cust_row["assignee_id"] is None

        # Staff posts first public reply -> sets first_response_at
        pub1 = "We are checking your shipment right now."
        r1 = sup.post(
            f"/v1/tickets/{tid}/messages",
            json={"body": pub1, "visibility": "public"},
        )
        assert r1.status_code == 201
        first_ts = sup.get(f"/v1/dashboard/inbox/{tid}").json()["ticket"]["first_response_at"]
        assert first_ts is not None

        # Second public reply -> does NOT overwrite first_response_at
        pub2 = "Replacement options have been verified."
        r2 = mgr.post(
            f"/v1/tickets/{tid}/messages",
            json={"body": pub2, "visibility": "public"},
        )
        assert r2.status_code == 201
        assert sup.get(f"/v1/dashboard/inbox/{tid}").json()["ticket"]["first_response_at"] == first_ts

        # Customer sees both public replies (masked staff author), still zero internal notes
        cust_msgs = cust.get(f"/v1/tickets/{tid}/messages").json()
        assert [m["body"] for m in cust_msgs] == [pub1, pub2]
        assert all(m["author_id"] is None and m["author_label"] == "Support team" for m in cust_msgs)

        # Staff resolves ticket; customer replying reopens it
        assert sup.patch(f"/v1/operations/tickets/{tid}", json={"status": "closed"}).status_code == 200
        cust_reply = "Thanks, could you also confirm the ETA?"
        rr = cust.post(
            f"/v1/tickets/{tid}/messages",
            json={"body": cust_reply, "visibility": "public"},
        )
        assert rr.status_code == 201
        reopened = sup.get(f"/v1/dashboard/inbox/{tid}").json()["ticket"]
        assert reopened["status"] == "open"
        assert reopened["first_response_at"] == first_ts

        # Verify append-only TicketMessage
        with Session(db) as s:
            m = s.scalars(select(TicketMessage)).first()
            m.body = "tampered"
            with pytest.raises(ValueError, match="Append-only"):
                s.flush()
            s.rollback()
        with Session(db) as s:
            m = s.scalars(select(TicketMessage)).first()
            s.delete(m)
            with pytest.raises(ValueError, match="Append-only"):
                s.flush()
            s.rollback()

        # Verify NO message body appears in security_events or logs
        with Session(db) as s:
            events = s.scalars(select(SecurityEvent)).all()
            event_blob = str([(e.kind, e.reason, e.resource_id) for e in events])
            for body_text in (secret_note, pub1, pub2, cust_reply):
                assert body_text not in event_blob
                assert body_text not in caplog.text

        # Confirm SLA_HOURS config defaults match spec
        assert SLA_HOURS == {"urgent": 4, "high": 24, "normal": 72}
    finally:
        for c in (cust, other, foreign, sup, mgr, adm):
            c.close()
        api.app.dependency_overrides.clear()


def test_login_errors_no_enumeration_and_origin_block(db, monkeypatch):
    monkeypatch.setenv("RESOLVE_BROWSER_ORIGIN", "http://127.0.0.1:5173")
    monkeypatch.setenv("RESOLVE_LOGIN_LIMIT", "3")
    api.app.dependency_overrides[api.default_engine] = lambda: db
    accounts(db)
    try:
        with TestClient(api.app, client=("127.0.0.1", 54321)) as c:
            headers = {
                "Origin": "http://127.0.0.1:5173",
                "X-Resolve-Tab": "11111111111111111111111111111111",
            }
            # Blocked origin returns 403 with clear message
            bad_origin = c.post(
                "/v1/browser/login",
                json=credentials("customer"),
                headers={**headers, "Origin": "http://localhost:5173"},
            )
            assert bad_origin.status_code == 403
            assert "origin" in bad_origin.json()["error"]["message"].lower()

            # Wrong password vs nonexistent account return identical 401 message
            wrong_pw = c.post(
                "/v1/browser/login",
                json={**credentials("customer"), "password": "wrong-password-123456"},
                headers=headers,
            )
            no_user = c.post(
                "/v1/browser/login",
                json={"email": "nobody@resolve.test", "password": "wrong-password-123456", "tenant_id": 1},
                headers=headers,
            )
            assert wrong_pw.status_code == 401 and no_user.status_code == 401
            assert wrong_pw.json() == no_user.json()

            # Exceeding per-email limit returns 429
            for _ in range(2):
                c.post(
                    "/v1/browser/login",
                    json={**credentials("customer"), "password": "wrong-password-123456"},
                    headers=headers,
                )
            limited = c.post(
                "/v1/browser/login",
                json={**credentials("customer"), "password": "wrong-password-123456"},
                headers=headers,
            )
            assert limited.status_code == 429
    finally:
        api.app.dependency_overrides.clear()


def test_reopen_ticket_always_gets_fresh_sla_due_date(db):
    api.app.dependency_overrides[api.default_engine] = lambda: db
    accounts(db)
    old_created = now() - timedelta(days=5)
    past_due = now() - timedelta(days=2)
    with Session(db) as s, s.begin():
        # 1) Backfilled closed ticket with NULL sla_due_at
        t_null = SupportTicket(
            tenant_id=1,
            customer_id=1,
            subject="Backfilled closed",
            status="closed",
            priority="high",
            sla_due_at=None,
            sla_manual=False,
            created_at=old_created,
            updated_at=old_created,
        )
        # 2) Closed ticket with expired default sla_due_at
        t_expired = SupportTicket(
            tenant_id=1,
            customer_id=1,
            subject="Expired closed default",
            status="closed",
            priority="urgent",
            sla_due_at=past_due,
            sla_manual=False,
            created_at=old_created,
            updated_at=old_created,
        )
        # 3) Closed ticket with expired manual sla_due_at (reopened by staff)
        t_manual = SupportTicket(
            tenant_id=1,
            customer_id=1,
            subject="Expired closed manual",
            status="closed",
            priority="normal",
            sla_due_at=past_due,
            sla_manual=True,
            created_at=old_created,
            updated_at=old_created,
        )
        s.add_all([t_null, t_expired, t_manual])
        s.flush()
        id_null, id_expired, id_manual = t_null.ticket_id, t_expired.ticket_id, t_manual.ticket_id

    cust = TestClient(api.app, client=("127.0.0.1", 54321))
    sup = TestClient(api.app, client=("127.0.0.1", 54321))
    signin(cust, "customer")
    signin(sup, "support")
    try:
        # Customer reopens backfilled closed ticket (sla_due_at was NULL)
        before = now()
        r1 = cust.post(
            f"/v1/tickets/{id_null}/messages",
            json={"body": "Please take another look.", "visibility": "public"},
        )
        after = now()
        assert r1.status_code == 201
        d1 = sup.get(f"/v1/dashboard/inbox/{id_null}").json()["ticket"]
        due1 = datetime.fromisoformat(d1["sla_due_at"])
        assert d1["status"] == "open" and d1["sla_manual"] is False and d1["overdue"] is False
        assert default_sla_due("high", before) - timedelta(seconds=2) <= due1 <= default_sla_due("high", after) + timedelta(seconds=2)

        # Customer reopens closed ticket with past SLA -> fresh urgent (4h) due date from reopen
        before = now()
        r2 = cust.post(
            f"/v1/tickets/{id_expired}/messages",
            json={"body": "Issue came back.", "visibility": "public"},
        )
        after = now()
        assert r2.status_code == 201
        d2 = sup.get(f"/v1/dashboard/inbox/{id_expired}").json()["ticket"]
        due2 = datetime.fromisoformat(d2["sla_due_at"])
        assert d2["status"] == "open" and d2["sla_manual"] is False and d2["overdue"] is False
        assert default_sla_due("urgent", before) - timedelta(seconds=2) <= due2 <= default_sla_due("urgent", after) + timedelta(seconds=2)

        # Staff reopens closed ticket with expired manual SLA -> fresh normal (72h) default from reopen
        before = now()
        r3 = sup.patch(f"/v1/operations/tickets/{id_manual}", json={"status": "open"})
        after = now()
        assert r3.status_code == 200
        d3 = r3.json()
        due3 = datetime.fromisoformat(d3["sla_due_at"])
        assert d3["status"] == "open" and d3["sla_manual"] is False and d3["overdue"] is False
        assert default_sla_due("normal", before) - timedelta(seconds=2) <= due3 <= default_sla_due("normal", after) + timedelta(seconds=2)

        # Staff reopening WITH an explicit manual SLA in the same PATCH -> manual due date wins
        assert sup.patch(f"/v1/operations/tickets/{id_manual}", json={"status": "closed"}).status_code == 200
        manual_due = (now() + timedelta(hours=12)).replace(microsecond=0)
        r4 = sup.patch(
            f"/v1/operations/tickets/{id_manual}",
            json={"status": "open", "sla_due_at": manual_due.isoformat()},
        )
        assert r4.status_code == 200
        assert r4.json()["sla_manual"] is True
        assert datetime.fromisoformat(r4.json()["sla_due_at"]) == manual_due
    finally:
        cust.close()
        sup.close()
        api.app.dependency_overrides.clear()


def test_internal_note_excluded_from_linked_ai_context_and_all_apis(db):
    from src.core.config import Identity
    from src.database.models import Conversation
    from src.workflows import storage
    from src.workflows.types import Limits

    api.app.dependency_overrides[api.default_engine] = lambda: db
    accounts(db)
    cust = TestClient(api.app, client=("127.0.0.1", 54321))
    sup = TestClient(api.app, client=("127.0.0.1", 54321))
    mgr = TestClient(api.app, client=("127.0.0.1", 54321))
    adm = TestClient(api.app, client=("127.0.0.1", 54321))
    for client, role in ((cust, "customer"), (sup, "support"), (mgr, "manager"), (adm, "administrator")):
        signin(client, role)
    try:
        # Escalate inside an AI conversation to create a ticket genuinely linked via workflow_ref
        esc = cust.post("/chat", json={"message": "I need to speak to a human about order 1001"})
        assert esc.status_code == 200
        sid = esc.json()["session_id"]
        wid = esc.json()["workflow_id"]
        tid = esc.json()["ticket_id"]
        assert tid is not None

        secret = "INTERNAL-ONLY-AI-CANARY-449911"
        note_res = sup.post(
            f"/v1/tickets/{tid}/messages",
            json={"body": secret, "visibility": "internal"},
        )
        assert note_res.status_code == 201

        # Verify storage.history() and storage.conversation() (direct AI prompt context) exclude it
        owner = Identity(tenant_id=1, customer_id=1)
        with Session(db) as s:
            conv = s.scalar(select(Conversation).filter_by(session_id=sid, tenant_id=1, customer_id=1))
            hist = storage.history(s, owner, conv.id, Limits.configured())
        assert secret not in str(hist)
        assert secret not in str(storage.conversation(db, owner, sid))

        # Follow-up turn in the exact same linked AI conversation must not contain it
        followup = cust.post("/chat", json={"message": "Where is my order 1001?", "session_id": sid})
        assert followup.status_code == 200
        assert secret not in str(followup.json())

        # Check every customer, audit, and security-event read surface
        for resp in (
            cust.get("/v1/tickets"),
            cust.get(f"/v1/tickets/{tid}/messages"),
            cust.get("/v1/dashboard/inbox"),
            cust.get(f"/v1/dashboard/inbox/{tid}"),
            cust.get("/v1/conversations"),
            cust.get(f"/v1/conversations/{sid}"),
            cust.get("/v1/dashboard/threads"),
            cust.get(f"/v1/dashboard/threads/{sid}"),
            cust.get(f"/v1/workflows/{wid}"),
            mgr.get("/v1/operations/audit"),
            adm.get("/v1/admin/security-events"),
        ):
            assert resp.status_code == 200
            assert secret not in resp.text

        # Staff DOES still see it on the internal-capable endpoints
        assert secret in sup.get(f"/v1/tickets/{tid}/messages").text
        assert secret in sup.get(f"/v1/dashboard/inbox/{tid}").text
    finally:
        for client in (cust, sup, mgr, adm):
            client.close()
        api.app.dependency_overrides.clear()
