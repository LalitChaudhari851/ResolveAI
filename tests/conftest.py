# ruff: noqa: E402
"""Isolated application resources. Never touch a configured development database."""

import os
import secrets
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

# These tests never consume a user's dotenv, provider keys or live telemetry.
os.environ.update(
    PYTHON_DOTENV_DISABLED="1",
    RESOLVE_PROVIDER="offline",
    RESOLVE_TOOL_TRANSPORT="direct",
    RESOLVE_KNOWLEDGE_PROVIDER="local_faq",
    RESOLVE_ENV="test",
    RESOLVE_OFFLINE_FIXTURES="1",
    RESOLVE_JWT_SECRET=secrets.token_urlsafe(48),
    RESOLVE_ARGON_MEMORY="19456",
    RESOLVE_ARGON_TIME="2",
    RESOLVE_CUMULATIVE_POLICY="outstanding",
    RESOLVE_LOGIN_LIMIT="10",
    RESOLVE_ACCESS_SECONDS="900",
    RESOLVE_SESSION_SECONDS="604800",
    RESOLVE_LOCAL_DEMO="1",
    RESOLVE_DEMO_ROLE="customer",
    RESOLVE_APPROVAL_SECONDS="86400",
    RESOLVE_CONFIRM_BELOW="25",
    RESOLVE_SUPPORT_THROUGH="100",
    RESOLVE_FALLBACK="",
    RESOLVE_AGENT_MODE="multi",
    RESOLVE_KEEP_FINISHED_CHECKPOINTS="0",
    RESOLVE_DEMO_TENANT="1",
    RESOLVE_DEMO_CUSTOMER="1",
    LANGSMITH_TRACING="false",
    LANGCHAIN_TRACING_V2="false",
    STREAMLIT_BROWSER_GATHER_USAGE_STATS="false",
    STREAMLIT_SERVER_ADDRESS="127.0.0.1",
    RESOLVE_DATABASE_URL="sqlite://",
)
for setting in list(os.environ):
    if setting.startswith(("RESOLVE_MAX_", "TRUSTRAG_")):
        os.environ.pop(setting)
for name in ("GROQ_API_KEY", "GEMINI_API_KEY", "GEMINI_API_KEYS", "GOOGLE_API_KEY"):
    os.environ.pop(name, None)

from src.backend.seed import seed
from src.core.config import Identity
from src.database.engine import get_engine

ROOT = Path(__file__).resolve().parents[1]
OWNER = Identity(tenant_id=1, customer_id=1)


def migrate(engine, action="upgrade"):
    config = Config(str(ROOT / "alembic.ini"))
    with engine.begin() as connection:
        config.attributes["connection"] = connection
        if action == "upgrade":
            command.upgrade(config, "head")
        elif action == "downgrade":
            command.downgrade(config, "base")
        else:
            command.check(config)


@pytest.fixture(params=["sqlite", pytest.param("postgres", marks=pytest.mark.postgres)])
def database(request, tmp_path):
    if request.param == "sqlite":
        engine = get_engine(f"sqlite:///{(tmp_path / 'test.db').as_posix()}")
        try:
            yield engine
        finally:
            engine.dispose()
        return
    raw = os.getenv("RESOLVE_TEST_DATABASE_URL")
    if not raw:
        pytest.skip("Set RESOLVE_TEST_DATABASE_URL for isolated PostgreSQL integration")
    url = make_url(raw)
    if (
        url.get_backend_name() != "postgresql"
        or url.host not in {"127.0.0.1", "localhost", "::1"}
        or url.database != "resolveai_test"
        or url.query
    ):
        pytest.fail("Require loopback PostgreSQL resolveai_test without query parameters")
    schema = "test_" + uuid4().hex
    admin = get_engine(raw)
    with admin.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    try:
        scoped = url.update_query_dict({"options": f"-csearch_path={schema}"})
        engine = get_engine(scoped.render_as_string(hide_password=False))
        try:
            with engine.connect() as connection:
                assert connection.scalar(text("select current_schema()")) == schema
            yield engine
        finally:
            engine.dispose()
    finally:
        with admin.begin() as connection:
            connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        admin.dispose()


@pytest.fixture
def db(database):
    migrate(database)
    with Session(database) as session:
        seed(session, customers=6, orders=18)
    return database


@pytest.fixture
def owner():
    return OWNER


PASSWORDS = {
    k: secrets.token_urlsafe(26)
    for k in ("customer", "support", "manager", "administrator", "other", "foreign")
}


def accounts(db):
    from src.services.security import provision

    with Session(db) as s, s.begin():
        for name, password in PASSWORDS.items():
            role = "customer" if name in {"other", "foreign"} else name
            provision(
                s,
                name + "@resolve.test",
                password,
                2 if name == "foreign" else 1,
                role,
                (2 if name == "other" else 1) if role == "customer" else None,
            )


def credentials(name):
    return dict(
        email=name + "@resolve.test",
        password=PASSWORDS[name],
        tenant_id=2 if name == "foreign" else 1,
    )


def signin(client, name="customer"):
    result = client.post("/v1/auth/login", json=credentials(name))
    if result.status_code != 200:
        raise AssertionError(f"Sign in failed ({result.status_code})")
    client.headers["Authorization"] = "Bearer " + result.json()["access_token"]
    return result.json()


@pytest.fixture
def client(db, owner):
    from fastapi.testclient import TestClient

    import api

    api.app.dependency_overrides[api.default_engine] = lambda: db
    accounts(db)
    try:
        with TestClient(api.app, client=("127.0.0.1", 54321)) as c:
            signin(c)
            yield c
    finally:
        api.app.dependency_overrides.clear()


@pytest.fixture(scope="session", autouse=True)
def migrated_default(tmp_path_factory):
    # Existing API and Streamlit tests use the default engine across request threads.
    from streamlit import config as st_config

    # AppTest runs without CLI flags. Supply the same binding as the demo commands.
    st_config.set_option("server.address", "127.0.0.1")
    from src.database.engine import default_engine

    path = tmp_path_factory.mktemp("app") / "demo.db"
    os.environ["RESOLVE_DATABASE_URL"] = f"sqlite:///{path.as_posix()}"
    default_engine.cache_clear()
    engine = default_engine()
    migrate(engine)
    with Session(engine) as session:
        seed(session, orders=10)
    accounts(engine)
    yield
    engine.dispose()
    default_engine.cache_clear()


@pytest.fixture
def browser(monkeypatch):
    import streamlit as st
    from fastapi.testclient import TestClient
    from streamlit.testing.v1 import AppTest

    import api
    from src import ui_client

    with TestClient(api.app) as backend:

        def send(method, path, **kwargs):
            tokens = st.session_state.get("_credentials")
            headers = {"Authorization": "Bearer " + tokens["access_token"]} if tokens else {}
            return backend.request(method, path, headers=headers, **kwargs)

        monkeypatch.setattr(ui_client, "send", send)

        def launch(name=None):
            ui = AppTest.from_file("app.py").run(timeout=60)
            if name:
                ui.text_input[0].set_value(credentials(name)["email"])
                ui.text_input[1].set_value(credentials(name)["password"])
                ui.button[0].click().run(timeout=60)
                assert not ui.exception and "_credentials" in ui.session_state
            return ui

        yield launch
