"""A reply supplies data, never authority or evidence of execution."""

from tests.conftest import signin
from tests.integration.test_approval_api import URL


def ask(client, text, previous=None, sid="p9", **kwargs):
    body = dict(message=text, session_id=sid, **kwargs)
    if previous:
        body["reply_to"] = previous["workflow_id"]
    response = client.post("/chat", json=body)
    assert response.status_code == 200, response.text
    return response.json()


def answer(client, prompt, word="yes"):
    return client.post(
        f"{URL}/{prompt['approval_id']}/reply",
        json=dict(session_id=prompt["session_id"], answer=word, version=1),
    )


def test_collect_correct_and_replay(client, db):
    start = ask(client, "I want a refund for order 1001")
    assert start["status"] == "clarify" and "1001" in start["reply"]
    db.dispose()
    first = ask(client, "ten dollars", start)
    assert "10.00 USD" in first["reply"] and first["status"] == "waiting"
    revised = ask(client, "Actually, make it fifteen", first, request_id="edit")
    assert revised["status"] == "waiting" and "15.00 USD" in revised["reply"]
    assert not revised.get("receipt")
    assert ask(client, "Actually, make it fifteen", first, request_id="edit") == revised
    assert answer(client, first).status_code == 409
    assert client.get(URL + "/" + first["approval_id"]).json()["status"] == "CANCELLED"
    assert (
        client.post(
            "/chat", json=dict(message="make it $3", session_id="p9", reply_to=first["workflow_id"])
        ).status_code
        == 409
    )
    details = answer(client, revised).json()
    assert details["current_balance"] == "64.99" and details["status"] == "COMPLETED"
    assert answer(client, revised).json()["refund_id"] == details["refund_id"]


def test_amount_first_cancel_and_isolation(client):
    start = ask(client, "Refund $8")
    assert start["status"] == "clarify" and "8.00" in start["reply"]
    assert not ask(client, "1001", sid="unrelated").get("approval_id")
    signin(client, "other")
    assert not ask(client, "1001").get("approval_id")
    signin(client)
    first = ask(client, "order 1001", start)
    assert "8.00 USD" in first["reply"] and first["approval_id"]
    changed = ask(client, "use order 1006 instead", first)
    assert "8.00 USD" in changed["reply"] and "1006" in changed["reply"]
    assert answer(client, first).status_code == 409
    stop = ask(client, "cancel it", changed)
    assert "cancelled" in stop["reply"]
    assert answer(client, changed).status_code == 409
    assert client.get(URL + "/" + changed["approval_id"]).json()["status"] == "CANCELLED"
    assert not ask(client, "yes", stop).get("receipt")


def test_ambiguous_draft_cancellation_and_no_implicit_decision(client):
    start = ask(client, "Request a partial refund for order 1001")
    ambiguous = ask(client, "ten dollars or twelve dollars", start)
    assert ambiguous["status"] == "clarify" and not ambiguous.get("approval_id")
    cancelled = ask(client, "no thanks", ambiguous)
    assert "cancelled" in cancelled["reply"]
    assert not ask(client, "ten dollars", cancelled).get("approval_id")
    ask(client, "I need a refund for order 1001")
    summary = ask(client, "ten dollars")
    assert "prepare" in summary["reply"] and not summary.get("approval_id")
    assert ask(client, "prepare", summary)["approval_id"]
    assert client.get(URL).json()["total"] == 1


def test_pronouns_only_resolve_verified_unique_references(client):
    ask(client, "Where is order 1001?")
    assert ask(client, "Where is my other order?")["status"] == "clarify"
    ask(client, "1006")
    other = ask(client, "What about my other order?")
    assert "1001" in other["reply"] and other["status"] == "completed"
    refund = ask(client, "Refund it for ten dollars", other)
    assert "1001" in refund["reply"] and refund["approval_id"]
    ask(client, "Where is order 1009?")
    assert ask(client, "What about my other order?")["status"] == "clarify"
    assert answer(client, refund).status_code == 409


def test_corrections_recheck_owner_and_thresholds(client):
    first = ask(client, "Refund $5 for order 1001")
    large = ask(client, "make it $35", first)
    assert answer(client, large).status_code == 403
    # Customer 2 cannot reuse the customer's prompt or request their order.
    signin(client, "other")
    assert answer(client, large).status_code == 404
    start = ask(client, "Refund $7")
    denied = ask(client, "1001", start)
    assert not denied.get("approval_id") and not denied.get("receipt")
    assert client.get(URL).json()["total"] == 0
    signin(client)
    assert client.get(URL + "/" + large["approval_id"]).json()["status"] == "PENDING"


def test_failed_correction_keeps_original_and_never_confirms_it(client):
    first = ask(client, "Refund $5 for order 1001")
    rejected = ask(client, "make it $900", first)
    assert not rejected.get("approval_id") and not rejected.get("receipt")
    assert "couldn't replace" in rejected["reply"]
    assert answer(client, first).status_code == 409
    original = client.get(URL + "/" + first["approval_id"]).json()
    assert original["status"] == "PENDING" and original["current_balance"] == "79.99"
    assert client.get(URL).json()["total"] == 1


def test_order_and_amount_choices_keep_only_unambiguous_details(client):
    prompt = ask(client, "Refund $9 for order 1001 or order 1006")
    assert prompt["status"] == "clarify" and "9.00" in prompt["reply"]
    first = ask(client, "1006", prompt)
    assert "1006" in first["reply"] and "9.00 USD" in first["reply"]
    assert answer(client, first, "no").json()["status"] == "CANCELLED"
    prompt = ask(client, "Refund $11 or $13 for order 1001")
    assert prompt["status"] == "clarify" and "1001" in prompt["reply"]
    second = ask(client, "thirteen", prompt)
    assert "1001" in second["reply"] and "13.00 USD" in second["reply"]
    assert not second.get("receipt")


def test_cross_customer_correction_cannot_replace_owned_request(client):
    first = ask(client, "Refund $7 for order 1001")
    # Synthetic order 1013 is owned by customer 2 of the same tenant.
    result = ask(client, "change the order to 1013", first)
    assert not result.get("approval_id") and not result.get("receipt")
    assert client.get(URL + "/" + first["approval_id"]).json()["status"] == "PENDING"
    assert client.get(URL).json()["total"] == 1
    assert answer(client, first).status_code == 409
