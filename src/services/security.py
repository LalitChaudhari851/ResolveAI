"""Credential lifecycle, live tenant grants and append-only security events."""

import os
import re
import secrets
from datetime import timedelta
from hashlib import sha256
from uuid import uuid4

import jwt
from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError
from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from src.core.config import Identity
from src.core.exceptions import BusinessError, InvalidRequestError, ResourceNotFoundError
from src.database.engine import transaction
from src.database.models import (
    Customer,
    LoginBucket,
    Membership,
    RefreshToken,
    SecurityEvent,
    User,
    UserSession,
    now,
)
from src.logging_config import request_context
from src.services.approval_policy import Actor, Forbidden

ROLES = {
    "customer": frozenset(
        "orders payments refund.request refund.confirm refund.cancel chat tickets.read reviews.read".split()
    ),
    "support": frozenset(
        "cases tickets.read tickets.manage reviews.read refund.standard refund.reject".split()
    ),
    "manager": frozenset(
        "cases tickets.read tickets.manage reviews.read refund.standard refund.high refund.reject operations.audit metrics knowledge.manage".split()
    ),
    "administrator": frozenset("users memberships roles sessions.revoke security.audit knowledge.manage".split()),
}
TOOLS = {
    **dict.fromkeys(["status", "track", "details", "history", "investigate", "cancel"], "orders"),
    **dict.fromkeys(["payment", "transactions", "reconcile", "pay"], "payments"),
    **dict.fromkeys(
        ["eligibility", "refund_status", "return", "replacement", "propose"], "refund.request"
    ),
    "policy": "chat",
    "escalate": "chat",
}


ROLES = {role: permissions | {"account"} for role, permissions in ROLES.items()}


class Unauthorized(BusinessError):
    status = 401
    message = "Authentication failed."


class Throttled(BusinessError):
    status = 429
    message = "Too many attempts. Try again later."


class ConfigurationError(BusinessError):
    status = 503
    message = "Authentication unavailable."


def setting(name, default, low, high):
    try:
        n = int(os.getenv("RESOLVE_" + name, str(default)))
    except ValueError:
        raise ConfigurationError() from None
    if not low <= n <= high:
        raise ConfigurationError()
    return n


def signing():
    key = os.getenv("RESOLVE_JWT_SECRET", "")
    if not re.fullmatch(r"[A-Za-z0-9_-]{43,256}", key) or len(set(key)) < 16:
        raise ConfigurationError()
    return key


def hasher():
    return PasswordHasher(
        type=Type.ID,
        memory_cost=setting("ARGON_MEMORY", 65536, 19456, 262144),
        time_cost=setting("ARGON_TIME", 3, 2, 10),
        parallelism=setting("ARGON_PARALLELISM", 1, 1, 8),
    )


def normalize(email):
    value = email.strip().casefold()
    if not re.fullmatch(r"[a-z0-9._%+-]+@[a-z0-9.-]+\.[a-z]{2,63}", value) or len(value) > 254:
        raise InvalidRequestError()
    return value


def password_hash(password, email):
    if (
        not 15 <= len(password) <= 128
        or len(set(password)) < 8
        or email.split("@")[0] in password.casefold()
        or password.casefold() in {"password123456789", "123456789012345", "qwertyuiopasdfgh"}
    ):
        raise InvalidRequestError(
            "Use a unique passphrase of 15 to 128 characters without the account name."
        )
    return hasher().hash(password)


def matches(encoded, password):
    try:
        return hasher().verify(encoded, password)
    except (VerificationError, InvalidHashError):
        return False


def audit(
    db,
    kind,
    tenant_id,
    actor_id,
    resource="session",
    resource_id=None,
    reason="ok",
    outcome="success",
):
    db.add(
        SecurityEvent(
            kind=kind,
            tenant_id=tenant_id,
            actor_id=actor_id,
            resource=resource,
            resource_id=resource_id,
            reason=reason,
            outcome=outcome,
            correlation_id=request_context.get().get("correlation_id", uuid4().hex),
        )
    )


def require(actor, permission):
    if permission not in ROLES.get(actor.role, ()):
        raise Forbidden()
    return actor


def membership(db, uid, tenant, lock=False):
    stmt = (
        select(User, Membership)
        .join(Membership, User.id == Membership.user_id)
        .where(User.id == uid, Membership.tenant_id == tenant)
    )
    pair = db.execute(stmt.with_for_update() if lock else stmt).first()
    if not pair or not pair.User.active or not pair.Membership.active:
        raise Forbidden()
    return pair


def live_actor(db, uid, tenant, sid=None, lock=False):
    u, m = membership(db, uid, tenant, lock)
    if sid:
        stmt = select(UserSession).filter_by(id=sid, user_id=uid, tenant_id=tenant)
        session = db.scalar(stmt.with_for_update() if lock else stmt)
        if not session or session.revoked_at or session.expires_at <= now():
            raise Forbidden()
    return Actor(tenant, m.role, m.customer_id, u.id, sid)


def check_actor(db, actor, perm, lock=False):
    if not actor.user_id or not actor.session_id:
        raise Forbidden()
    current = live_actor(db, actor.user_id, actor.tenant_id, actor.session_id, lock)
    if current != actor:
        raise Forbidden()
    return require(current, perm)


def check_owner(db, identity, perm, lock=False):
    if identity.user_id:
        check_actor(db, Actor.customer(identity), perm, lock)
    else:
        from src.services.approval_policy import demo_enabled

        if not demo_enabled():
            raise Forbidden()


def check_tool(run, task):
    if not run.principal.user_id:
        if task.tool == "settle" and not run.w.settings.get("command"):
            raise Forbidden()
        from src.services.approval_policy import demo_enabled

        if not demo_enabled():
            raise Forbidden()
        return
    if task.tool not in TOOLS:
        raise Forbidden()
    with transaction(run.engine) as db:
        check_owner(db, run.principal, TOOLS[task.tool])


def customer_identity(actor):
    require(actor, "chat")
    return Identity(
        tenant_id=actor.tenant_id,
        customer_id=actor.customer_id,
        user_id=actor.user_id,
        session_id=actor.session_id,
    )


def provision(db, email, password, tenant, role, customer_id=None, by=None):
    email = normalize(email)
    if role not in ROLES or (role == "customer") != (customer_id is not None):
        raise InvalidRequestError()
    if customer_id and not db.get(Customer, (tenant, customer_id)):
        raise ResourceNotFoundError()
    if db.scalar(select(User.id).filter_by(email=email)) or (
        customer_id
        and db.scalar(
            select(Membership.user_id).filter_by(tenant_id=tenant, customer_id=customer_id)
        )
    ):
        raise BusinessError("Account unavailable.")
    u = User(id=uuid4().hex, email=email, password_hash=password_hash(password, email))
    db.add(u)
    db.flush()
    db.add(Membership(tenant_id=tenant, user_id=u.id, role=role, customer_id=customer_id))
    audit(db, "account.created", tenant, by, "user", u.id, reason=role)
    db.flush()
    return u


def throttle(db, key, limit):
    digest = sha256(key.encode()).hexdigest()
    insert = pg_insert if db.get_bind().dialect.name == "postgresql" else sqlite_insert
    db.execute(insert(LoginBucket).values(digest=digest).on_conflict_do_nothing())
    row = db.scalar(select(LoginBucket).filter_by(digest=digest).with_for_update())
    if now() - row.started >= timedelta(minutes=5):
        row.started = now()
        row.attempts = 0
    row.attempts += 1
    return row.attempts <= limit


def issue(db, session):
    issued = int(now().timestamp())
    expires = min(
        int(session.expires_at.timestamp()), issued + setting("ACCESS_SECONDS", 900, 30, 3600)
    )
    claims = dict(
        iss="resolveai",
        aud="resolveai-api",
        sub=session.user_id,
        sid=session.id,
        jti=uuid4().hex,
        iat=issued,
        exp=expires,
        type="access",
    )
    access = jwt.encode(claims, signing(), algorithm="HS256")
    raw = "ra_" + secrets.token_urlsafe(48)
    db.add(RefreshToken(digest=sha256(raw.encode()).hexdigest(), session_id=session.id))
    return dict(
        access_token=access, refresh_token=raw, token_type="bearer", expires_in=expires - issued
    )


def login(engine, email, password, tenant, peer):
    signing()
    email = normalize(email)
    with transaction(engine, write=True) as db:
        source_ok = throttle(db, "login:" + peer, 100)
        user_ok = throttle(db, "email:" + email, setting("LOGIN_LIMIT", 10, 3, 100))
        row = db.execute(
            select(User, Membership)
            .join(Membership, Membership.user_id == User.id)
            .where(User.email == email, Membership.tenant_id == tenant)
            .with_for_update()
        ).first()
        if not source_ok or not user_ok:
            error = Throttled()
        elif not row:
            hasher().hash(password)
            error = Unauthorized()
        elif (
            not matches(row.User.password_hash, password)
            or not row.User.active
            or not row.Membership.active
        ):
            row.User.failed += 1
            error = Unauthorized()
        else:
            u = row.User
            if hasher().check_needs_rehash(u.password_hash):
                u.password_hash = hasher().hash(password)
            u.last_login = now()
            u.failed = 0
            bucket = db.get(LoginBucket, sha256(("email:" + email).encode()).hexdigest())
            bucket.attempts = 0
            session = UserSession(
                id=uuid4().hex,
                user_id=u.id,
                tenant_id=tenant,
                expires_at=now()
                + timedelta(seconds=setting("SESSION_SECONDS", 604800, 60, 2592000)),
            )
            db.add(session)
            db.flush()
            audit(db, "login", tenant, u.id)
            return issue(db, session)
        audit(
            db,
            "login.failed",
            tenant if row else None,
            row.User.id if row else None,
            reason=type(error).__name__,
            outcome="denied",
        )
    raise error


def authenticate(engine, raw):
    names = ["sub", "iss", "aud", "exp", "iat", "jti", "sid", "type"]
    try:
        decoded = jwt.decode(
            raw,
            signing(),
            algorithms=["HS256"],
            issuer="resolveai",
            audience="resolveai-api",
            options={"require": names, "strict_aud": True},
        )
        if (
            decoded["type"] != "access"
            or any(type(decoded[k]) is not int for k in ("exp", "iat"))
            or decoded["exp"] <= decoded["iat"]
            or decoded["exp"] - decoded["iat"] > setting("ACCESS_SECONDS", 900, 30, 3600)
            or any(not re.fullmatch("[a-f0-9]{32}", decoded[k]) for k in ("sub", "sid", "jti"))
        ):
            raise Unauthorized()
        with transaction(engine) as db:
            session = db.get(UserSession, decoded["sid"])
            if not session or session.user_id != decoded["sub"]:
                raise Unauthorized()
            return live_actor(db, decoded["sub"], session.tenant_id, session.id)
    except (jwt.PyJWTError, TypeError, ValueError, OverflowError, Forbidden):
        raise Unauthorized() from None


def refresh(engine, raw, peer):
    signing()
    with transaction(engine, write=True) as db:
        if not throttle(db, "renew:" + peer, 200):
            raise Throttled()
        digest = sha256(raw.encode()).hexdigest()
        link = db.scalar(select(RefreshToken.session_id).filter_by(digest=digest))
        if not link:
            failure = Unauthorized()
        else:
            stmt = select(UserSession).filter_by(id=link)
            session = db.scalar(stmt.with_for_update())
            row = db.get(RefreshToken, digest)
            failure = Unauthorized()
            if row.used_at:
                session.revoked_at = now()
                audit(
                    db,
                    "refresh.reuse",
                    session.tenant_id,
                    session.user_id,
                    reason="already_rotated",
                    outcome="denied",
                )
            elif not session.revoked_at and session.expires_at > now():
                try:
                    membership(db, session.user_id, session.tenant_id)
                except Forbidden:
                    session.revoked_at = now()
                else:
                    row.used_at = now()
                    audit(db, "refresh", session.tenant_id, session.user_id)
                    return issue(db, session)
    raise failure


def revoke(db, uid, tenant=None, sid=None):
    stmt = update(UserSession).where(UserSession.user_id == uid, UserSession.revoked_at.is_(None))
    if tenant is not None:
        stmt = stmt.where(UserSession.tenant_id == tenant)
    if sid:
        stmt = stmt.where(UserSession.id == sid)
    return db.execute(stmt.values(revoked_at=now())).rowcount
