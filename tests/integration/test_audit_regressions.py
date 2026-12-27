"""Customer-visible regressions from the post-merge audit."""

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from src.database.models import ArticleVersion, SecurityEvent, now
from src.services import approvals
from src.services.chat import safe_reply, safe_text
from tests.conftest import signin
from tests.integration.test_approval_api import URL, proposal


def chat(client, message):
    result = client.post("/chat", json={"message": message})
    assert result.status_code == 200
    return result.json()


def test_ambiguous_amount_and_conditions_never_default_to_full(client):
    for message in (
        "Refund order 1001 for ten dollars if eligible",
        "Refund $15 for order 1001 for ten dollars",
        "Full refund order 1001 for ten dollars",
        "Refund order 1001 for zero dollars",
        "Refund order 1009 for damage if eligible",
        "Refund order 1001 for half",
        "Refund order 1001 for twenty",
    ):
        reply = chat(client, message)
        assert not reply.get("approval_id")
        assert "exact USD amount" in reply["reply"]
    assert client.get(URL).json()["total"] == 0
    approved = proposal(client, "Refund $10 for order 1001 for damage")
    row = client.get(f"{URL}/{approved}").json()
    assert (row["amount"], row["level"], row["status"]) == ("10.00", "customer", "PENDING")


def test_paid_before_shipping_requires_support(client):
    assert "before shipment" in chat(client, "Can I cancel order 1003?")["reply"]
    assert "recorded as paid" in chat(client, "Pay for order 1003 using card")["reply"]
    reply = chat(client, "Can I cancel order 1003?")["reply"].lower()
    assert "not eligible" in reply and "support" in reply
    refused = client.post("/v1/orders/1003/cancel")
    assert refused.status_code == 409 and "support" in refused.text.lower()
    assert "support" in chat(client, "Refund order 1003")["reply"].lower()
    assert client.get(URL).json()["total"] == 0


def test_ticket_message_replay_scoped_and_audited_once(client, db):
    tid = client.get("/v1/dashboard/inbox").json()[0]["ticket_id"]
    path = f"/v1/tickets/{tid}/messages"
    headers = {"Idempotency-Key": "invoice-retry"}
    body = {"body": "Please check on my invoice"}
    with ThreadPoolExecutor(2) as pool:
        first, second = list(
            pool.map(lambda _: client.post(path, json=body, headers=headers), range(2))
        )
    assert first.status_code == 201
    assert second.status_code == 201 and second.json() == first.json()
    assert client.post(path, json=body, headers=headers).json() == first.json()
    assert client.post(path, json={"body": "Changed"}, headers=headers).status_code == 409
    assert sum(m["body"] == body["body"] for m in client.get(path).json()) == 1
    with Session(db) as s:
        events = s.scalars(
            select(SecurityEvent).filter_by(kind="ticket.reply", resource_id=str(tid))
        )
        assert len(list(events)) == 1
    signin(client, "other")
    assert client.post(path, json=body, headers=headers).status_code == 404
    signin(client, "support")
    note = body | {"visibility": "internal"}
    assert client.post(path, json=note, headers=headers).status_code == 201
    assert client.post(path, json=body, headers=headers).status_code == 409
    signin(client)
    assert all(m["visibility"] == "public" for m in client.get(path).json())


def test_expiry_without_manager_sweep(client, monkeypatch):
    expired = proposal(client, "Full refund order 1006")
    other = proposal(client)
    monkeypatch.setattr(approvals, "now", lambda: now() + timedelta(days=2))
    new = proposal(client, "Full refund order 1006")
    assert new and new != expired
    assert client.get(f"{URL}/{other}").json()["status"] == "EXPIRED"
    assert client.get(URL + "?status=PENDING").json()["total"] == 1
    assert client.get(f"{URL}/{expired}").json()["status"] == "EXPIRED"
    alerts = client.get("/v1/notifications").json()
    assert sorted(n["approval"] for n in alerts if n["kind"] == "EXPIRED") == sorted(
        [expired, other]
    )
    assert client.post(URL + "/expire-due").json()["processed"] == 0


def test_idle_sweep_records_only_one_expiry(client, db, monkeypatch):
    aid = proposal(client)
    monkeypatch.setattr(approvals, "now", lambda: now() + timedelta(days=2))
    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(approvals.expire_idle, [db, db])) == [0, 1]
    detail = client.get(f"{URL}/{aid}").json()
    assert detail["workflow_status"] == "blocked"
    assert detail["status"] == "EXPIRED" and detail["refund_id"] is None
    history = client.get(f"{URL}/{aid}/history").json()
    assert [e["status"] for e in history] == ["PENDING", "EXPIRED"]


def test_login_help_preserves_guidance_and_citation(client, monkeypatch):
    monkeypatch.setenv("RESOLVE_KNOWLEDGE_PROVIDER", "synthetic")
    reply = chat(client, "I need help with my login")["reply"]
    assert "existing sessions" in reply and "Contact support" in reply
    assert "account-t0-v2" in reply and "[redacted]" not in reply
    assert "private" not in safe_text("my password is private phrase")
    assert "private" not in safe_reply(reply + " password: private phrase")


def test_article_search_before_paging_with_literal_wildcards(client, db):
    with Session(db) as s, s.begin():
        for i in range(29):
            s.add(
                ArticleVersion(
                    tenant_id=2 if i == 28 else 1,
                    article_id=f"article-{i}",
                    version=1,
                    title="Orchard pickup" if i in (0, 27, 28) else f"Other {i}",
                    body="Special 10%_offer" if i == 0 else "Ordinary",
                    stage="draft" if i == 27 else "published",
                    created_at=now() + timedelta(seconds=i),
                )
            )
    path = "/v1/articles"
    assert all(row["id"] != "article-0" for row in client.get(path).json())
    for search in ["orchard", "%_offer"]:
        rows = client.get(path, params={"search": search}).json()
        assert [row["id"] for row in rows] == ["article-0"]
    assert client.get(path + "?search=orchard&offset=1").json() == []
    assert client.get(path + "?manage=true&search=orchard").status_code == 403
    signin(client, "manager")
    assert len(client.get(path + "?manage=true&search=orchard").json()) == 2
