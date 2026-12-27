from src.database.engine import default_engine
from src.services.approval_policy import Actor
from src.services.approval_queries import detail


def click(ui, label):
    next(b for b in ui.button if b.label == label).click().run(timeout=60)
    assert not ui.exception


def test_reviewer_dashboard_decision_and_history(owner, browser):
    engine = default_engine()
    customer = browser("customer")
    customer.chat_input[0].set_value("Full refund order 1001").run(timeout=60)
    r = customer.session_state["last_trace"]
    ui = browser("manager")
    assert not ui.exception and not ui.chat_input
    assert len(ui.metric) == 8
    click(ui, "Reject request")
    assert any("reason" in e.value for e in ui.error)
    ui.text_area[0].set_value("Checked synthetic records")
    click(ui, "Approve refund")
    assert detail(engine, Actor.customer(owner), r["approval_id"]).status == "COMPLETED"
    ui.selectbox[0].select("COMPLETED").run(timeout=60)
    assert not ui.exception and any("receipt" in item.value for item in ui.success)
    assert not any(b.label == "Approve refund" for b in ui.button)


def test_customer_dashboard_confirmation(owner, browser):
    ui = browser("customer")
    ui.chat_input[0].set_value("Refund $10 for order 1006").run(timeout=60)
    assert not ui.exception
    aid = ui.session_state["last_trace"]["approval_id"]
    ui.radio[0].set_value("Refund requests").run(timeout=60)
    assert not ui.exception and not any(b.label == "Approve refund" for b in ui.button)
    click(ui, "Confirm refund of 10.00 USD")
    assert detail(default_engine(), Actor.customer(owner), aid).status == "COMPLETED"
