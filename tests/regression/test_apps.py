from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage
from sqlalchemy.orm import Session

import api
from src import orchestrator, tools
from src.agents import base
from src.backend.seed import seed
from src.database.engine import get_engine
from src.database.models import Base


def test_streamlit_startup_and_safe_turn(monkeypatch, browser):
    def fake_turn(*a, **kw):
        return dict(reply="Demo answer", trace=[], agent="order", usage={"total_tokens": 12})

    monkeypatch.setattr(api, "run_orchestrator", fake_turn)
    ui = browser("customer")
    assert not ui.exception and len(ui.chat_input) == 1
    ui.chat_input[0].set_value("Status of 1001?").run(timeout=60)
    assert not ui.exception
    assert not ui.error, [e.value for e in ui.error]
    assert ui.session_state["total_tokens"] == 12
    assert ui.session_state["messages"][-1]["content"] == "Demo answer"


def test_scripted_graph_uses_real_tools_without_exposing_names(monkeypatch):
    engine = get_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        seed(session, orders=10)
    monkeypatch.setattr(tools, "_engine", engine)

    class Script:
        def bind_tools(self, allowed):
            return self

        def invoke(self, messages):
            if isinstance(messages, str):
                return AIMessage(content="ORDER")
            if messages[-1].type == "tool":
                assert "Ben Torres" not in messages[-1].content
                assert "Mechanical Keyboard" in messages[-1].content
                return AIMessage(content="Mechanical Keyboard")
            return AIMessage(
                content="",
                tool_calls=[{"name": "get_order_details", "args": {"order_id": 1002}, "id": "1"}],
            )

    monkeypatch.setattr(orchestrator, "get_llm", Script)
    monkeypatch.setattr(base, "get_llm", Script)
    result = orchestrator.run_orchestrator("Which item is in 1002?")
    assert result["reply"] == "Mechanical Keyboard"
    assert "customer_name" not in result["trace"][0]["result"]
    engine.dispose()


def test_unmigrated_store_fails_readiness_without_schema_creation(tmp_path):
    engine = get_engine(f"sqlite:///{(tmp_path / 'empty.db').as_posix()}")
    api.app.dependency_overrides[api.default_engine] = lambda: engine
    try:
        with TestClient(api.app) as client:
            assert client.get("/health").status_code == 200
            assert client.get("/ready").status_code == 503
        from sqlalchemy import inspect

        assert inspect(engine).get_table_names() == []
    finally:
        api.app.dependency_overrides.clear()
        engine.dispose()
