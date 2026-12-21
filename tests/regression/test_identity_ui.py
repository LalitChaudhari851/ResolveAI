"""Two Streamlit sessions against the same authenticated FastAPI backend."""

from tests.conftest import credentials
from tests.regression.test_approval_dashboard import click


def test_unauthenticated_and_bad_password(browser):
    ui = browser()
    assert not ui.radio and not ui.chat_input and not ui.metric
    ui.text_input[0].set_value(credentials("customer")["email"])
    ui.text_input[1].set_value("invalid")
    click(ui, "Sign in")
    assert ui.error and "Sign-in failed" in ui.error[0].value
    assert "_credentials" not in ui.session_state and not ui.radio


def test_separate_browser_sessions_logout_and_relogin(browser):
    customer = browser("customer")
    reviewer = browser("support")
    assert reviewer.radio[0].value == "Refund review" and not reviewer.chat_input
    assert not reviewer.metric and "User management" not in reviewer.radio[0].options
    assert customer.radio[0].value == "Customer chat"
    customer.chat_input[0].set_value("Track order 1002").run(timeout=60)
    assert customer.session_state["messages"]
    click(customer, "Sign out")
    for key in ("_credentials", "last_trace", "messages", "session_id", "draft", "total_tokens"):
        assert key not in customer.session_state
    assert not customer.chat_input
    reviewer.radio[0].set_value("Support tickets").run(timeout=60)
    assert not reviewer.error and "_credentials" in reviewer.session_state
    customer.text_input[0].set_value(credentials("administrator")["email"])
    customer.text_input[1].set_value(credentials("administrator")["password"])
    click(customer, "Sign in")
    assert customer.radio[0].value == "User management" and not customer.chat_input
    assert "messages" not in customer.session_state and not customer.error
    customer.radio[0].set_value("Security events").run(timeout=60)
    assert customer.dataframe and not customer.exception


def test_expired_access_renews_then_revocation_clears(browser):
    ui = browser("customer")
    tokens = ui.session_state["_credentials"]
    tokens["access_token"] = "expired"
    ui.run(timeout=60)
    assert ui.chat_input and ui.session_state["_credentials"]["access_token"] != "expired"
    from src.database.engine import default_engine, transaction
    from src.services import security

    actor = security.authenticate(
        default_engine(), ui.session_state["_credentials"]["access_token"]
    )
    with transaction(default_engine(), write=True) as s:
        security.revoke(s, actor.user_id, actor.tenant_id, actor.session_id)
    ui.run(timeout=60)
    assert ui.warning and "session ended" in ui.warning[0].value
    assert "_credentials" not in ui.session_state and not ui.chat_input
