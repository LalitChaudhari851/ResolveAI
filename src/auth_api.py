"""Bearer authentication and tenant-scoped account administration."""

from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, Field, SecretStr
from sqlalchemy import Engine, func, select

from src.core.exceptions import InvalidRequestError, ResourceNotFoundError
from src.database.engine import default_engine, transaction
from src.database.models import Membership, SecurityEvent, User, UserSession, now
from src.services import security as sec
from src.services.approval_policy import Actor, Forbidden

router = APIRouter(prefix="/v1/auth", tags=["Authentication"])
admin = APIRouter(prefix="/v1/admin", tags=["Administration"])
Database = Annotated[Engine, Depends(default_engine)]
bearer = HTTPBearer(auto_error=False)


def current(
    request: Request,
    db: Database,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
):
    request.state.engine = db
    if not credentials:
        raise sec.Unauthorized()
    who = sec.authenticate(db, credentials.credentials)
    request.state.actor = who
    return who


Principal = Annotated[Actor, Depends(current)]


def allowed(permission):
    def check(actor: Principal):
        return sec.require(actor, permission)

    return check


Admin = Annotated[Actor, Depends(allowed("users"))]
Limit = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0)]
Role = Literal["customer", "support", "manager", "administrator"]
Password = Annotated[SecretStr, Field(min_length=1, max_length=128)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Login(Input):
    email: str = Field(max_length=254)
    password: Password
    tenant_id: int = Field(default=1, ge=1, le=2147483647)


class Renewal(Input):
    refresh_token: SecretStr = Field(min_length=1, max_length=128)


class Change(Input):
    current_password: Password
    new_password: Password


class Tokens(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str
    expires_in: int


class Account(BaseModel):
    id: str
    email: str
    role: Role
    tenant_id: int
    customer_id: int | None
    active: bool
    membership_active: bool
    last_login: datetime | None


class NewAccount(Input):
    email: str = Field(max_length=254)
    password: Password
    role: Role
    customer_id: int | None = Field(default=None, ge=1, le=2147483647)


class Edit(Input):
    email: str | None = Field(default=None, min_length=3, max_length=254)
    role: Literal["support", "manager"] | None = None
    membership_active: bool | None = None


class SessionInfo(BaseModel):
    id: str
    created_at: datetime
    expires_at: datetime
    current: bool


class EventInfo(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    created_at: datetime
    actor_id: str | None
    kind: str
    resource: str
    resource_id: str | None
    correlation_id: str
    outcome: str
    reason: str


def account(user, m):
    return Account(
        id=user.id,
        email=user.email,
        active=user.active,
        last_login=user.last_login,
        tenant_id=m.tenant_id,
        role=m.role,
        customer_id=m.customer_id,
        membership_active=m.active,
    )


def source(request):
    return request.client.host if request.client else "unknown"


@router.post("/login", response_model=Tokens)
def login(body: Login, request: Request, db: Database):
    return sec.login(
        db, body.email, body.password.get_secret_value(), body.tenant_id, source(request)
    )


@router.post("/refresh", response_model=Tokens)
def refresh(body: Renewal, request: Request, db: Database):
    return sec.refresh(db, body.refresh_token.get_secret_value(), source(request))


@router.get("/me", response_model=Account)
def me(actor: Principal, db: Database):
    with transaction(db) as s:
        return account(*sec.membership(s, actor.user_id, actor.tenant_id))


def end_session(db, actor, kind, sid=None):
    with transaction(db, write=True) as s:
        count = sec.revoke(s, actor.user_id, actor.tenant_id if sid else None, sid)
        if not count:
            raise ResourceNotFoundError()
        sec.audit(s, kind, actor.tenant_id, actor.user_id)
    return {"revoked": count}


@router.post("/logout")
def logout(actor: Principal, db: Database) -> dict[str, int]:
    return end_session(db, actor, "logout", actor.session_id)


@router.post("/logout-all")
def logout_all(actor: Principal, db: Database) -> dict[str, int]:
    return end_session(db, actor, "logout.all")


@router.post("/change-password")
def change(body: Change, actor: Principal, db: Database) -> dict[str, bool]:
    with transaction(db, write=True) as s:
        sec.check_actor(s, actor, "account", True)
        user = s.get(User, actor.user_id)
        old = body.current_password.get_secret_value()
        new = body.new_password.get_secret_value()
        if not sec.matches(user.password_hash, old) or old == new:
            raise InvalidRequestError()
        user.password_hash = sec.password_hash(new, user.email)
        user.credentials_changed = now()
        sec.revoke(s, user.id)
        sec.audit(s, "password.changed", actor.tenant_id, user.id, "user", user.id)
    return {"changed": True}


def session_list(db, actor, user_id):
    with transaction(db) as s:
        rows = s.scalars(
            select(UserSession)
            .filter_by(user_id=user_id, tenant_id=actor.tenant_id, revoked_at=None)
            .where(UserSession.expires_at > now())
            .order_by(UserSession.created_at.desc())
        )
        return [
            SessionInfo(
                id=r.id,
                current=r.id == actor.session_id,
                created_at=r.created_at,
                expires_at=r.expires_at,
            )
            for r in rows
        ]


@router.get("/sessions")
def sessions(actor: Principal, db: Database) -> list[SessionInfo]:
    return session_list(db, actor, actor.user_id)


@router.delete("/sessions/{sid}")
def revoke_one(sid: str, actor: Principal, db: Database) -> dict[str, int]:
    return end_session(db, actor, "session.revoked", sid)


@admin.get("/users")
def users(
    actor: Admin,
    db: Database,
    offset: Offset = 0,
    limit: Limit = 25,
    search: str = "",
    role: Role | None = None,
) -> list[Account]:
    with transaction(db) as s:
        rows = s.execute(
            select(User, Membership)
            .join(Membership, Membership.user_id == User.id)
            .where(Membership.tenant_id == actor.tenant_id)
            .where(
                User.email.contains(search.lower(), autoescape=True),
                Membership.role == role if role else True,
            )
            .order_by(User.email)
            .offset(offset)
            .limit(limit)
        )
        return [account(*pair) for pair in rows]


@admin.post("/users", status_code=201, response_model=Account)
def create(body: NewAccount, actor: Admin, db: Database):
    if body.role == "administrator":
        raise Forbidden()
    with transaction(db, write=True) as s:
        sec.check_actor(s, actor, "memberships", True)
        u = sec.provision(
            s,
            body.email,
            body.password.get_secret_value(),
            actor.tenant_id,
            body.role,
            body.customer_id,
            actor.user_id,
        )
        return account(u, s.get(Membership, (u.id, actor.tenant_id)))


def target(s, actor, user_id, permission):
    sec.check_actor(s, actor, permission, True)
    if user_id == actor.user_id:
        raise Forbidden()
    pair = s.execute(
        select(User, Membership)
        .join(Membership, Membership.user_id == User.id)
        .where(Membership.tenant_id == actor.tenant_id, User.id == user_id)
        .with_for_update()
    ).first()
    if not pair:
        raise ResourceNotFoundError()
    if pair.Membership.role == "administrator":
        raise Forbidden()
    return pair


@admin.patch("/users/{user_id}", response_model=Account)
def edit(user_id: str, body: Edit, actor: Admin, db: Database):
    if body.role is None and body.membership_active is None and body.email is None:
        raise InvalidRequestError()
    with transaction(db, write=True) as s:
        u, m = target(s, actor, user_id, "roles")
        if body.email is not None:
            single_tenant(s, u.id)
            email = sec.normalize(body.email)
            if s.scalar(select(User.id).where(User.email == email, User.id != u.id)):
                raise InvalidRequestError("Email unavailable.")
            u.email = email
            u.credentials_changed = now()
            sec.audit(s, "account.edited", actor.tenant_id, actor.user_id, "user", u.id)
        if body.role:
            if m.customer_id:
                raise Forbidden()
            m.role = body.role
            sec.audit(
                s, "role.changed", actor.tenant_id, actor.user_id, "user", u.id, reason=m.role
            )
        if body.membership_active is not None:
            m.active = body.membership_active
            sec.audit(
                s,
                "membership.changed",
                actor.tenant_id,
                actor.user_id,
                "user",
                u.id,
                reason="active" if m.active else "suspended",
            )
        sec.revoke(s, u.id, actor.tenant_id)
        return account(u, m)


def switch(db, actor, user_id, active):
    with transaction(db, write=True) as s:
        u, m = target(s, actor, user_id, "users")
        if s.scalar(select(func.count()).select_from(Membership).filter_by(user_id=u.id)) != 1:
            raise Forbidden()
        u.active = active
        sec.revoke(s, u.id, actor.tenant_id)
        sec.audit(
            s,
            "account.enabled" if active else "account.disabled",
            actor.tenant_id,
            actor.user_id,
            "user",
            u.id,
        )
        return account(u, m)


@admin.post("/users/{user_id}/disable", response_model=Account)
def disable(user_id: str, actor: Admin, db: Database):
    return switch(db, actor, user_id, False)


@admin.post("/users/{user_id}/enable", response_model=Account)
def enable(user_id: str, actor: Admin, db: Database):
    return switch(db, actor, user_id, True)


@admin.get("/users/{user_id}/sessions")
def inspect_sessions(user_id: str, actor: Admin, db: Database) -> list[SessionInfo]:
    return session_list(db, actor, user_id)


@admin.delete("/users/{user_id}/sessions")
def revoke_sessions(user_id: str, actor: Admin, db: Database) -> dict[str, int]:
    with transaction(db, write=True) as s:
        target(s, actor, user_id, "sessions.revoke")
        count = sec.revoke(s, user_id, actor.tenant_id)
        sec.audit(s, "sessions.revoked", actor.tenant_id, actor.user_id, "user", user_id)
        return {"revoked": count}


@admin.get("/security-events", response_model=list[EventInfo])
def events(actor: Admin, db: Database, offset: Offset = 0, limit: Limit = 25):
    sec.require(actor, "security.audit")
    with transaction(db) as s:
        return list(
            s.scalars(
                select(SecurityEvent)
                .filter_by(tenant_id=actor.tenant_id)
                .order_by(SecurityEvent.id.desc())
                .offset(offset)
                .limit(limit)
            )
        )


class ResetPassword(Input):
    new_password: Password


def single_tenant(s, user_id):
    if s.scalar(select(func.count()).select_from(Membership).filter_by(user_id=user_id)) != 1:
        raise Forbidden()


@admin.post("/users/{user_id}/reset-password")
def reset(user_id: str, body: ResetPassword, actor: Admin, db: Database):
    with transaction(db, write=True) as s:
        u, _ = target(s, actor, user_id, "users")
        single_tenant(s, user_id)
        u.password_hash = sec.password_hash(body.new_password.get_secret_value(), u.email)
        u.credentials_changed = now()
        sec.revoke(s, u.id)
        sec.audit(s, "password.reset", actor.tenant_id, actor.user_id, "user", u.id)
        return {"changed": True}
