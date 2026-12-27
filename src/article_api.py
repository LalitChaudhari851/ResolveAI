"""Tenant-owned articles for human readers. Never loaded into model prompts."""

from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, Query
from pydantic import Field
from sqlalchemy import select

from src.auth_api import Database, Input, Limit, Offset, Principal
from src.core.exceptions import BusinessError, InvalidRequestError, ResourceNotFoundError
from src.database.engine import transaction
from src.database.models import ArticleVersion as V
from src.database.models import Tenant
from src.services import security as sec

router = APIRouter(prefix="/v1/articles", tags=["Workspace knowledge"])


class Content(Input):
    title: str = Field(min_length=1, max_length=120)
    body: str = Field(min_length=1, max_length=12000)


def view(v):
    return dict(
        id=v.article_id,
        version=v.version,
        title=v.title,
        body=v.body,
        stage=v.stage,
        date=v.created_at,
    )


@router.get("")
def articles(
    db: Database,
    actor: Principal,
    manage: bool = False,
    offset: Offset = 0,
    limit: Limit = 25,
    search: str = Query("", max_length=200),
):
    sec.require(actor, "knowledge.manage" if manage else "account")
    with transaction(db) as s:
        stmt = select(V).filter_by(tenant_id=actor.tenant_id)
        if not manage:
            stmt = stmt.filter_by(stage="published")
        if term := search.strip():
            stmt = stmt.where((V.title + " " + V.body).icontains(term, autoescape=True))
        return [
            view(v)
            for v in s.scalars(
                stmt.order_by(V.created_at.desc(), V.article_id, V.version.desc())
                .limit(limit)
                .offset(offset)
            )
        ]


def add(s, actor, data, article_id, version):
    title = data.title.strip()
    body = data.body.strip()
    if not title or not body or any(ord(c) < 32 and c not in "\n\t\r" for c in title + body):
        raise InvalidRequestError("Use nonempty plain text.")
    row = V(
        tenant_id=actor.tenant_id,
        article_id=article_id,
        version=version,
        title=title,
        body=body,
        stage="draft",
    )
    s.add(row)
    s.flush()
    sec.audit(
        s,
        "article.saved",
        actor.tenant_id,
        actor.user_id,
        "article",
        article_id,
        reason=str(version),
    )
    return view(row)


@router.post("", status_code=201)
def create(body: Content, db: Database, actor: Principal):
    with transaction(db, write=True) as s:
        sec.check_actor(s, actor, "knowledge.manage", True)
        return add(s, actor, body, uuid4().hex, 1)


@router.post("/{article_id}/{version}/{action}")
def change(
    article_id: str,
    version: int,
    action: Literal["edit", "publish", "archive"],
    actor: Principal,
    db: Database,
    body: Content | None = None,
):
    with transaction(db, write=True) as s:
        sec.check_actor(s, actor, "knowledge.manage", True)
        tid = actor.tenant_id
        # Serialize version selection, including concurrent inserts into the same article.
        s.get(Tenant, tid, with_for_update=True)
        stmt = select(V).filter_by(tenant_id=tid, article_id=article_id)
        current = s.scalar(stmt.order_by(V.version.desc()).limit(1).with_for_update())
        if current is None:
            raise ResourceNotFoundError()
        if current.version != version or current.stage == "archived":
            raise BusinessError("This edition is no longer current.")
        if action == "edit":
            if not body:
                raise InvalidRequestError()
            if current.stage == "draft":
                current.stage = "superseded"
            return add(s, actor, body, article_id, version + 1)
        if action == "publish" and current.stage != "draft":
            raise BusinessError()
        for old in s.scalars(stmt.filter_by(stage="published")):
            old.stage = "superseded"
        current.stage = "published" if action == "publish" else "archived"
        sec.audit(
            s,
            "article." + current.stage,
            tid,
            actor.user_id,
            "article",
            article_id,
            reason=str(version),
        )
        return view(current)
