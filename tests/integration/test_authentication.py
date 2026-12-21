"""Exercise public boundaries with throwaway credentials and real server state."""

import os
import secrets
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from hashlib import sha256
from threading import Barrier

import jwt
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from src.database.models import RefreshToken, SecurityEvent, User, UserSession, now
from src.services import security
from tests.conftest import credentials, signin

AUTH = "/v1/auth/"
ME = AUTH + "me"
SESSIONS = AUTH + "sessions"


def bearer(tokens):
    return {"Authorization": "Bearer " + tokens["access_token"]}


def renew(client, tokens):
    return client.post(AUTH + "refresh", json={"refresh_token": tokens["refresh_token"]})


def test_normalization_hash_upgrade_and_safe_claims(client, db, monkeypatch):
    monkeypatch.setenv("RESOLVE_ARGON_TIME", "3")
    user = credentials("customer")
    login = client.post(AUTH + "login", json=user | {"email": " Customer@RESOLVE.TEST "})
    assert login.status_code == 200
    t = login.json()
    assert t["expires_in"] == 900
    claims = jwt.decode(t["access_token"], options={"verify_signature": False})
    assert set(claims) == {"sub", "iss", "aud", "iat", "exp", "type", "sid", "jti"}
    view = client.get(ME).json()
    assert view["id"] == claims["sub"] and view["email"] == user["email"]
    assert not {"password", "password_hash", "failed"} & view.keys()
    with Session(db) as s:
        u = s.get(User, view["id"])
        assert (
            u.last_login
            and u.password_hash.startswith("$argon2id$")
            and not security.hasher().check_needs_rehash(u.password_hash)
        )
        assert u.password_hash != security.hasher().hash(user["password"])
        digest = sha256(t["refresh_token"].encode()).hexdigest()
        assert s.get(RefreshToken, digest).session_id == claims["sid"]


def test_generic_errors_and_throttle(client, db, monkeypatch):
    monkeypatch.setenv("RESOLVE_LOGIN_LIMIT", "3")
    wrong = credentials("customer") | {"password": secrets.token_hex(12)}
    failures = [
        client.post(AUTH + "login", json=x)
        for x in (wrong, wrong | {"email": "unknown@resolve.test"}, wrong | {"tenant_id": 2})
    ]
    assert all(r.status_code == 401 and r.json() == failures[0].json() for r in failures)
    assert client.post(AUTH + "login", json=wrong).status_code == 401
    assert client.post(AUTH + "login", json=credentials("customer")).status_code == 429
    with Session(db) as s, s.begin():
        assert s.scalar(select(User).filter_by(email=wrong["email"])).failed == 2
        from src.database.models import LoginBucket

        for row in s.scalars(select(LoginBucket)):
            row.started -= timedelta(minutes=6)
    signin(client)


def test_signature_claims_algorithm_and_expiration(client):
    token = signin(client)["access_token"]
    claims = jwt.decode(token, options={"verify_signature": False})
    secret = security.signing()
    bad = [
        jwt.encode(claims, secrets.token_urlsafe(48), algorithm="HS256"),
        jwt.encode(claims, secret, algorithm="HS384"),
        "ra_" + secrets.token_urlsafe(48),
    ]
    for fields in (
        {"exp": claims["iat"] - 1, "iat": claims["iat"] - 500},
        {"aud": "elsewhere"},
        {"iss": "untrusted"},
        {"type": "refresh"},
        {"sid": "bad"},
        {"sub": "f" * 32},
        {"jti": None},
        {"iat": claims["iat"] + 500},
        {"exp": claims["iat"] + 901},
    ):
        bad.append(jwt.encode(claims | fields, secret, algorithm="HS256"))
    for raw in bad:
        response = client.get(ME, headers={"Authorization": "Bearer " + raw})
        if response.status_code != 401:
            pytest.fail("Invalid bearer accepted")
        assert response.headers["WWW-Authenticate"] == "Bearer"


def test_refresh_rotates_and_reuse_revokes_family_only(client, db):
    other = signin(client)
    first = signin(client)
    new = renew(client, first)
    assert new.status_code == 200 and new.json() != first
    assert client.get(ME, headers=bearer(new.json())).status_code == 200
    db.dispose()
    assert renew(client, first).status_code == 401
    assert renew(client, new.json()).status_code == 401
    assert client.get(ME, headers=bearer(new.json())).status_code == 401
    assert client.get(ME, headers=bearer(other)).status_code == 200
    with Session(db) as s:
        assert s.scalar(select(SecurityEvent).filter_by(kind="refresh.reuse"))


def test_concurrent_refresh_single_use(client, db):
    t = signin(client)
    barrier = Barrier(2)

    def rotate(_):
        barrier.wait(timeout=10)
        try:
            return security.refresh(db, t["refresh_token"], "local")
        except security.Unauthorized:
            return None

    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(rotate, range(2)))
    assert sum(bool(r) for r in results) == 1
    assert client.get(ME).status_code == 401


def test_list_revoke_logout_and_global_logout(client):
    old = signin(client)
    sid = next(r["id"] for r in client.get(SESSIONS).json() if r["current"])
    signin(client, "other")
    assert client.delete(SESSIONS + "/" + sid).status_code == 404
    current = signin(client)
    assert client.delete(SESSIONS + "/" + sid).json() == {"revoked": 1}
    assert renew(client, old).status_code == 401
    assert client.post(AUTH + "logout").status_code == 200
    assert renew(client, current).status_code == 401
    second = signin(client)
    signin(client)
    assert client.post(AUTH + "logout-all").json()["revoked"] == 3
    assert client.get(ME).status_code == 401 and renew(client, second).status_code == 401


def test_password_change_invalidates_all_sessions(client):
    first = signin(client)
    signin(client)
    old = credentials("customer")
    new = secrets.token_urlsafe(28)
    url = AUTH + "change-password"
    for before, after in (
        (old["password"], "weak"),
        (new, new),
        (old["password"], old["password"]),
    ):
        assert (
            client.post(url, json=dict(current_password=before, new_password=after)).status_code
            == 422
        )
    assert (
        client.post(url, json=dict(current_password=old["password"], new_password=new)).status_code
        == 200
    )
    assert client.get(ME).status_code == 401 and renew(client, first).status_code == 401
    assert client.post(AUTH + "login", json=old).status_code == 401
    assert client.post(AUTH + "login", json=old | {"password": new}).status_code == 200


def test_absolute_session_deadline(client, db):
    tokens = signin(client)
    sid = next(r["id"] for r in client.get(SESSIONS).json() if r["current"])
    with Session(db) as s, s.begin():
        s.get(UserSession, sid).expires_at = now() - timedelta(seconds=1)
    assert client.get(ME).status_code == 401 and renew(client, tokens).status_code == 401


def test_fail_closed_and_minimal_health(client, monkeypatch):
    for key in ("", "x" * 64):
        monkeypatch.setenv("RESOLVE_JWT_SECRET", key)
        assert client.get("/health").json() == {"status": "ok"}
        assert client.get("/ready").status_code == 503
        assert client.get(ME).status_code == 503
        assert client.post(AUTH + "login", json=credentials("customer")).status_code == 503


def test_http_controls_and_sensitive_errors(client, caplog):
    t = signin(client)
    res = client.post(AUTH + "login", json=credentials("customer") | {"role": "manager"})
    assert res.status_code == 422
    assert all(
        v not in res.text + caplog.text
        for v in (
            credentials("customer")["password"],
            t["access_token"],
            t["refresh_token"],
            os.environ["RESOLVE_JWT_SECRET"],
        )
    )
    assert client.get("/health", headers={"Host": "invalid.test"}).status_code == 400
    assert client.post("/chat", content=iter([b"x" * 32768, b"x" * 32769])).status_code == 413
    r = client.get(ME, headers={"Origin": "https://unrelated.test"})
    assert "access-control-allow-origin" not in r.headers
    assert r.headers["cache-control"] == "no-store" and r.headers["x-frame-options"] == "DENY"
    assert "security" in client.get("/openapi.json").json()["paths"][ME]["get"]
