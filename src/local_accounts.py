"""Local-only mailbox. Only a process holding the local signing key can render a code."""

import hmac
import os
from datetime import timedelta
from hashlib import sha256
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, Request
from pydantic import Field, SecretStr
from sqlalchemy import func, select, update

from src.auth_api import Database, Input, Password, source
from src.core.exceptions import InvalidRequestError, ResourceNotFoundError
from src.database.engine import transaction
from src.database.models import Customer, LocalMail, Membership, Tenant, User, now
from src.services import security as sec

router = APIRouter(prefix="/v1/auth", tags=["Local accounts"])


def tenant():
    value = os.getenv("RESOLVE_SIGNUP_TENANT", "")
    if (
        os.getenv("RESOLVE_ENV") != "local"
        or not value.isascii()
        or not value.isdigit()
        or not 1 <= len(value) <= 9
        or not int(value)
    ):
        raise ResourceNotFoundError()
    return int(value)


def code(nonce):
    return hmac.digest(
        sec.signing().encode(), b"resolveai-outbox-v1:" + nonce.encode(), "sha256"
    ).hex()


def digest(token):
    return sha256(token.encode()).hexdigest()


class Address(Input):
    email: str = Field(min_length=1, max_length=254)


class Finish(Input):
    token: SecretStr = Field(min_length=1, max_length=128)
    password: Password


@router.get("/local-enabled")
def enabled():
    try:
        tenant()
    except ResourceNotFoundError:
        return {"enabled": False}
    return {"enabled": True}


def enqueue(db, body, request, purpose):
    tid = tenant()
    email = sec.normalize(body.email)
    response = {"message": "If eligible, check the local outbox for a code."}
    with transaction(db, write=True) as s:
        if not sec.throttle(s, "outbox:" + source(request), 30) or not sec.throttle(
            s, "outbox-email:" + email, 5
        ):
            return response
        if not s.get(Tenant, tid, with_for_update=True):
            raise ResourceNotFoundError()
        user = s.scalar(select(User).filter_by(email=email))
        if purpose == "signup":
            if user:
                return response
        elif (
            not user
            or not user.active
            or not s.scalar(select(Membership.active).filter_by(tenant_id=tid, user_id=user.id))
        ):
            return response
        issued = now()
        s.execute(
            update(LocalMail)
            .filter_by(tenant_id=tid, email=email, purpose=purpose, used_at=None)
            .values(used_at=issued)
        )
        nonce = uuid4().hex
        s.add(
            LocalMail(
                digest=digest(code(nonce)),
                nonce=nonce,
                email=email,
                tenant_id=tid,
                user_id=user.id if user else None,
                purpose=purpose,
                issued_at=issued,
                expires_at=issued + timedelta(minutes=20),
            )
        )
    return response


@router.post("/signup", status_code=202)
def signup(body: Address, request: Request, db: Database):
    return enqueue(db, body, request, "signup")


@router.post("/forgot-password", status_code=202)
def forgot(body: Address, request: Request, db: Database):
    return enqueue(db, body, request, "reset")


def consume(db, body, purpose: Literal["signup", "reset"]):
    tid = tenant()
    invalid = InvalidRequestError("Invalid or expired code.")
    password = body.password.get_secret_value()
    with transaction(db, write=True) as s:
        if not s.get(Tenant, tid, with_for_update=True):
            raise invalid
        mail = s.scalar(
            select(LocalMail)
            .filter_by(tenant_id=tid, purpose=purpose, digest=digest(body.token.get_secret_value()))
            .with_for_update()
        )
        if (
            not mail
            or mail.used_at
            or mail.expires_at <= now()
            or not hmac.compare_digest(digest(code(mail.nonce)), mail.digest)
        ):
            raise invalid
        if purpose == "signup":
            if s.scalar(select(User.id).filter_by(email=mail.email)):
                raise invalid
            cid = (
                s.scalar(select(func.max(Customer.customer_id)).filter_by(tenant_id=tid)) or 0
            ) + 1
            s.add(Customer(tenant_id=tid, customer_id=cid, name=f"Customer {cid}"))
            s.flush()
            u = sec.provision(s, mail.email, password, tid, "customer", cid)
            sec.audit(s, "email.verified", tid, u.id, "user", u.id)
        else:
            u = s.get(User, mail.user_id, with_for_update=True)
            if (
                not u
                or not u.active
                or u.email != mail.email
                or u.credentials_changed >= mail.issued_at
                or not s.scalar(
                    select(Membership.active)
                    .filter_by(tenant_id=tid, user_id=u.id)
                    .with_for_update()
                )
            ):
                raise invalid
            u.password_hash = sec.password_hash(password, u.email)
            u.credentials_changed = now()
            sec.revoke(s, u.id)
            sec.audit(s, "password.recovered", tid, u.id, "user", u.id)
        mail.used_at = now()
    return {"complete": True}


@router.post("/verify-email")
def verify(body: Finish, db: Database):
    return consume(db, body, "signup")


@router.post("/reset-password")
def recover(body: Finish, db: Database):
    return consume(db, body, "reset")
