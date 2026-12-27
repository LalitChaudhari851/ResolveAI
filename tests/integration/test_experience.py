import json
from datetime import timedelta

from src.database.models import now
from src.services import approvals
from tests.conftest import signin
from tests.integration.test_approval_api import DECISION, URL, proposal

THREADS = "/v1/dashboard/threads"
NOTICES = "/v1/notifications"


def test_stream_shares_turn_replay_and_authority(client):
    body = dict(request_id="same", message="Where is order 1001?")
    response = client.post("/chat/stream", json=body)
    assert response.headers["content-type"].startswith("application/x-ndjson")
    frames = [json.loads(row) for row in response.iter_lines()]
    assert frames[0]["stage"] == "accepted"
    assert "supervisor" in [row.get("stage") for row in frames]
    result = frames[-1]["result"]
    assert "".join(row.get("delta", "") for row in frames) == result["reply"]
    assert "delivered" in result["reply"].lower()
    assert client.post("/chat", json=body).json()["workflow_id"] == result["workflow_id"]
    conflict = client.post("/chat/stream", json=body | {"message": "Refund order 1001"})
    assert json.loads(list(conflict.iter_lines())[-1])["status"] == 409
    signin(client, "support")
    assert client.post("/chat/stream", json=body).status_code == 403
    client.headers.pop("Authorization")
    assert client.post("/chat/stream", json=body).status_code == 401


def test_stream_written_amount_goes_directly_to_confirmation(client, monkeypatch):
    monkeypatch.setenv("RESOLVE_KNOWLEDGE_PROVIDER", "synthetic")
    body = dict(message="Refund order 1001 for ten dollars", request_id="written-amount")
    response = client.post("/chat/stream", json=body)
    result = json.loads(list(response.iter_lines())[-1])["result"]
    assert result["status"] == "waiting"
    assert not result.get("ticket_id") and not result.get("receipt")
    assert "10.00 USD" in result["reply"] and "confirm" in result["reply"].lower()
    aid = result["approval_id"]
    assert client.post("/chat", json=body).json()["approval_id"] == aid
    assert client.get(URL).json()["total"] == 1
    row = client.get(f"{URL}/{aid}").json()
    assert (row["order_id"], row["amount"], row["level"]) == (1001, "10.00", "customer")
    assert row["status"] == "PENDING" and row["refund_id"] is None
    assert row["current_balance"] == "79.99" and "confirm" in row["actions"]


def test_stream_refund_amount_followup_is_bound_to_thread_and_replays(client, db, monkeypatch):
    monkeypatch.setenv("RESOLVE_KNOWLEDGE_PROVIDER", "synthetic")

    def ask(message, request, thread="refund-amount"):
        response = client.post(
            "/chat/stream",
            json=dict(message=message, session_id=thread, request_id=request),
        )
        return json.loads(list(response.iter_lines())[-1])["result"]

    initial = ask("Request a partial refund for order 1001", "start")
    assert initial["status"] == "clarify" and not initial.get("approval_id")
    db.dispose()
    unrelated = ask("1001 and ten dollars", "unrelated", "another-thread")
    assert not unrelated.get("approval_id") and not unrelated.get("ticket_id")
    followup = ask("1001 and ten dollars", "amount")
    assert followup["status"] == "waiting"
    assert not followup.get("ticket_id") and not followup.get("receipt")
    assert "10.00 USD" in followup["reply"]
    aid = followup["approval_id"]
    assert ask("1001 and ten dollars", "amount")["approval_id"] == aid
    row = client.get(f"{URL}/{aid}").json()
    assert (row["order_id"], row["amount"], row["level"]) == (1001, "10.00", "customer")
    assert row["status"] == "PENDING" and row["refund_id"] is None
    assert not ask("1001 and twenty dollars", "again").get("approval_id")
    assert client.get(URL).json()["total"] == 1


def test_refund_followup_rejects_mismatch_and_unsafe_amounts(client):
    def ask(message):
        response = client.post("/chat", json=dict(message=message, session_id="partial"))
        assert response.status_code == 200
        return response.json()

    assert ask("Request a partial refund for order 1001")["status"] == "clarify"
    for reply in (
        "ten dollars",
        "1006 and ten dollars",
        "1001",
        "1001 and $0",
        "1001 and $10.009",
        "1001 and ten euros",
        "1001 and ten dollars if eligible",
    ):
        result = ask(reply)
        assert result["status"] == "clarify" and not result.get("ticket_id")
    assert client.get(URL).json()["total"] == 0
    approved = ask("Order #1001, $12.34")
    assert client.get(URL + "/" + approved["approval_id"]).json()["amount"] == "12.34"


def test_typed_refund_answers_are_scoped_versioned_and_idempotent(client):
    turn = client.post("/chat", json={"message": "Refund order 1001 for ten dollars"}).json()
    path = f"{URL}/{turn['approval_id']}"
    reply = path + "/reply"
    body = dict(session_id=turn["session_id"], version=1, answer="yes")
    assert client.post(reply, json=body | {"answer": "yes if available"}).status_code == 422
    assert client.post(reply, json=body | {"session_id": "other"}).status_code == 404
    assert client.post(reply, json=body | {"version": 2}).status_code == 409
    for role in ("other", "foreign"):
        signin(client, role)
        assert client.post(reply, json=body).status_code == 404
    signin(client, "support")
    assert client.post(reply, json=body).status_code == 403
    signin(client)
    assert client.get(path).json()["status"] == "PENDING"
    result = client.post(reply, json=body).json()
    assert result["status"] == "COMPLETED" and result["amount"] == "10.00"
    assert result["current_balance"] == "69.99"
    assert client.post(reply, json=body).json()["refund_id"] == result["refund_id"]
    assert client.post(reply, json=body | {"answer": "no"}).status_code == 409
    assert [row["status"] for row in client.get(path + "/history").json()].count("COMPLETED") == 1


def test_typed_answer_never_falls_back_to_an_older_or_hidden_request(client):
    def ask(message):
        return client.post("/chat", json=dict(message=message, session_id="chat-1")).json()

    def answer(aid, word):
        return client.post(
            f"{URL}/{aid}/reply", json=dict(session_id="chat-1", version=1, answer=word)
        )

    first = ask("Refund $10 for order 1001")["approval_id"]
    second = ask("Refund $30 for order 1006")["approval_id"]
    assert answer(first, "yes").status_code == 409
    assert answer(second, "yes").status_code == 403
    cancelled = answer(second, "no").json()
    assert cancelled["status"] == "CANCELLED" and cancelled["refund_id"] is None
    assert answer(first, "yes").status_code == 409
    ask("Where is order 1002?")
    assert answer(first, "no").status_code == 409
    assert client.get(f"{URL}/{first}").json()["status"] == "PENDING"
    third = ask("Refund $5 for order 1009")["approval_id"]
    assert client.delete(THREADS + "/chat-1").status_code == 200
    assert answer(third, "yes").status_code == 404
    assert client.get(f"{URL}/{third}").json()["status"] == "PENDING"


def test_thread_visibility_preserves_review(client):
    body = dict(request_id="request1", session_id="parcel", message="Full refund order 1001")
    result = client.post("/chat", json=body).json()
    path = THREADS + "/parcel"
    title = {"title": "Headphones"}
    signin(client, "other")
    assert client.patch(path, json=title).status_code == 404
    assert client.delete(path).status_code == 404
    signin(client)
    assert client.patch(path, json=title).status_code == 200
    assert client.get(THREADS + "?search=phones").json()[0]["title"] == "Headphones"
    assert client.delete(path).status_code == 200
    assert client.get(THREADS).json() == []
    assert "parcel" not in client.get("/v1/conversations").json()
    for url in [
        path,
        "/v1/conversations/parcel",
        "/v1/workflows/" + result["workflow_id"],
        "/v1/requests/request1",
    ]:
        assert client.get(url).status_code == 404
    assert client.post("/chat", json=body).status_code == 404
    assert client.post("/chat", json=body | {"request_id": "new"}).status_code == 404
    signin(client, "support")
    response = client.post(URL + "/" + result["approval_id"] + "/approve", json=DECISION)
    assert response.json()["status"] == "COMPLETED"


def test_notifications_redact_decisions_and_isolate_reads(client):
    aid = proposal(client)
    signin(client, "support")
    assert client.post(URL + "/" + aid + "/reject", json=DECISION).status_code == 200
    feed = client.get(NOTICES)
    assert DECISION["reason"] not in feed.text
    notice = next(n for n in feed.json() if n.get("approval") == aid)
    assert notice["kind"] == "REJECTED"
    path = NOTICES + "/" + notice["id"] + "/read"
    assert client.post(path).status_code == 200
    assert client.get(NOTICES).json()[0]["read"]
    for role in ["foreign", "other"]:
        signin(client, role)
        assert aid not in client.get(NOTICES).text
        assert client.post(path).status_code == 404
    signin(client)
    assert not client.get(NOTICES).json()[0]["read"]
    signin(client, "administrator")
    assert client.get(NOTICES).status_code == 403


def test_notification_lifecycle(client, monkeypatch):
    approved = proposal(client)
    expired = proposal(client, "Full refund order 1006")
    signin(client, "manager")
    assert client.post(URL + "/" + approved + "/approve", json=DECISION).status_code == 200
    monkeypatch.setattr(approvals, "now", lambda: now() + timedelta(days=2))
    assert client.post(URL + "/expire-due").json()["processed"] == 1
    signin(client)
    events = {n["kind"]: n.get("approval") for n in client.get(NOTICES).json()}
    assert events["APPROVED"] == approved
    assert events["EXPIRED"] == expired


def test_urgent_ticket_alert(client):
    tid = client.get("/v1/dashboard/inbox").json()[0]["ticket_id"]
    signin(client, "support")
    assert (
        client.patch(f"/v1/operations/tickets/{tid}", json={"priority": "urgent"}).status_code
        == 200
    )
    signin(client)
    item = client.get(NOTICES).json()[0]
    assert item["kind"] == "ESCALATED" and item["ticket"] == tid
    assert set(item) == {"kind", "ticket", "date", "id", "read"}
