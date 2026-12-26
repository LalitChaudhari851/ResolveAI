import secrets
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from src.core.exceptions import InvalidRequestError
from src.database.models import LocalMail, Membership, User, now
from src.local_accounts import Finish, code, consume, digest
from tests.conftest import credentials, signin


def local(monkeypatch):
    monkeypatch.setenv("RESOLVE_ENV", "local")
    monkeypatch.setenv("RESOLVE_SIGNUP_TENANT", "1")


def token(db, email):
    with Session(db) as s:
        row = s.scalar(select(LocalMail).filter_by(email=email, used_at=None))
        value = code(row.nonce)
        assert digest(value) == row.digest and value not in str(row.__dict__)
        return value


def test_signup_scope_and_single_use(client, db, monkeypatch):
    email = "brandnew@resolve.test"
    url = "/v1/auth/signup"
    body = {"email": email}
    assert client.post(url, json=body).status_code == 404
    local(monkeypatch)
    for field in ({"tenant_id": 2}, {"role": "manager"}):
        assert client.post(url, json=body | field).status_code == 422
    sent = client.post(url, json=body)
    assert (
        sent.status_code == 202
        and sent.json() == client.post(url, json={"email": "customer@resolve.test"}).json()
    )
    password = secrets.token_urlsafe(26)
    verify = {"password": password, "token": token(db, email)}
    assert client.post("/v1/auth/login", json=body | {"password": password}).status_code == 401
    assert client.post("/v1/auth/reset-password", json=verify).status_code == 422
    assert client.post("/v1/auth/verify-email", json=verify).status_code == 200
    assert client.post("/v1/auth/verify-email", json=verify).status_code == 422
    with Session(db) as s:
        u = s.scalar(select(User).filter_by(email=email))
        m = s.get(Membership, (u.id, 1))
        assert m.role == "customer" and m.customer_id > 2
    assert client.post("/v1/auth/login", json=body | {"password": password}).status_code == 200
    assert (
        client.post(
            "/v1/auth/login", json=body | {"password": password, "tenant_id": 2}
        ).status_code
        == 401
    )


def test_reset_expiry_reissue_and_concurrent_consumption(client, db, monkeypatch):
    local(monkeypatch)
    url = "/v1/auth/forgot-password"
    email = credentials("customer")["email"]

    def send(address):
        return client.post(url, json={"email": address})

    assert (
        send(email).json()
        == send("missing@resolve.test").json()
        == send("foreign@resolve.test").json()
    )
    first = token(db, email)
    send(email)
    password = secrets.token_urlsafe(22)
    assert (
        client.post(
            "/v1/auth/reset-password", json={"token": first, "password": password}
        ).status_code
        == 422
    )
    expired = token(db, email)
    with Session(db) as s, s.begin():
        s.get(LocalMail, digest(expired)).expires_at = now() - timedelta(seconds=2)
    assert (
        client.post(
            "/v1/auth/reset-password", json={"token": expired, "password": password}
        ).status_code
        == 422
    )
    send(email)
    finish = Finish(token=token(db, email), password=password)

    def attempt(_):
        try:
            return consume(db, finish, "reset")["complete"]
        except InvalidRequestError:
            return False

    with ThreadPoolExecutor(2) as pool:
        assert sum(pool.map(attempt, range(2))) == 1
    assert client.get("/v1/auth/me").status_code == 401
    assert (
        client.post("/v1/auth/login", json={"email": email, "password": password}).status_code
        == 200
    )
    with Session(db) as s:
        assert not s.scalar(select(LocalMail).where(LocalMail.email != email))


def test_tenant_knowledge_lifecycle(client):
    url = "/v1/articles"
    data = {"title": "Shipping", "body": "Delivered by drone"}
    assert client.post(url, json=data).status_code == 403
    signin(client, "manager")
    a = client.post(url, json=data).json()
    path = f"{url}/{a['id']}"
    assert client.get(url).json() == []
    assert client.post(path + "/1/publish").status_code == 200
    signin(client, "administrator")
    assert client.post(path + "/1/edit", json=data | {"body": "Updated"}).json()["version"] == 2
    assert client.post(path + "/1/archive").status_code == 409
    assert client.get(url).json()[0]["body"] == data["body"]
    assert client.post(path + "/2/publish").status_code == 200
    signin(client, "support")
    assert client.get(url + "?manage=true").status_code == 403
    assert client.post(path + "/2/archive").status_code == 403
    assert client.get(url).json()[0]["body"] == "Updated"
    signin(client, "foreign")
    assert client.get(url).json() == []
    signin(client, "manager")
    assert client.post(path + "/2/archive").status_code == 200
    assert len(client.get(url + "?manage=true").json()) == 2
    signin(client, "customer")
    assert client.get(url).json() == []


def test_other_tenant_manager_cannot_edit_or_read_history(client, db):
    from src.services.security import provision

    password = secrets.token_urlsafe(24)
    with Session(db) as s, s.begin():
        provision(s, "lead@resolve.test", password, 2, "manager")
    signin(client, "manager")
    article = client.post("/v1/articles", json={"title": "Draft", "body": "Private draft"}).json()
    reply = client.post(
        "/v1/auth/login", json={"email": "lead@resolve.test", "password": password, "tenant_id": 2}
    )
    client.headers["Authorization"] = "Bearer " + reply.json()["access_token"]
    assert client.get("/v1/articles?manage=true").json() == []
    assert client.post(f"/v1/articles/{article['id']}/1/publish").status_code == 404
    assert client.post(f"/v1/articles/{article['id']}/1/archive").status_code == 404


def test_private_terminal_outbox(client, db, monkeypatch):
    from types import SimpleNamespace

    from src.backend import outbox

    local(monkeypatch)
    email = "trial@resolve.test"
    client.post("/v1/auth/signup", json={"email": email}).raise_for_status()
    monkeypatch.setattr(outbox, "default_engine", lambda: db)
    stream = SimpleNamespace(isatty=lambda: True)
    monkeypatch.setattr(outbox, "sys", SimpleNamespace(stdin=stream, stdout=stream))
    monkeypatch.setattr(outbox, "input", lambda _: email, raising=False)
    emitted = []
    monkeypatch.setattr(
        outbox, "print", lambda *args: emitted.append(digest(args[-1])), raising=False
    )
    outbox.main()
    assert emitted == [digest(token(db, email))]
    monkeypatch.setenv("RESOLVE_ENV", "production")
    for path in ("signup", "forgot-password"):
        assert client.post("/v1/auth/" + path, json={"email": email}).status_code == 404
