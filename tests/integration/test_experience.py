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


def test_thread_visibility_preserves_review(client):
    body = dict(request_id="request1", session_id="parcel", message="Refund order 1001")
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
    expired = proposal(client, "Refund order 1006")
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
