"""Tenant-filtered retrieval. Only pinned policy statements reach the renderer."""

import json
import os
import re
from dataclasses import dataclass
from functools import lru_cache
from hashlib import sha256
from time import perf_counter
from typing import Literal, Protocol
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field

from src.core.config import ROOT
from src.database.engine import transaction
from src.services import security
from src.services.approval_policy import Actor, Forbidden
from src.tools import _FAQ

TOPIC_PATTERNS = {
    "approval": r"\b(?:approval|thresholds?|manager.only|review tiers?)\b",
    "privacy": r"privacy|case notes|personal data|data handling|data retention|disclosure",
    "international": r"abroad|international|overseas|customs|import dut|cross.border",
    "warranty": r"warrant|manufacturing|defects?|proof of purchase",
    "damage": r"damag|broken|cracked|crushed|shattered",
    "replacement": r"replac|exchange|swap",
    "cancel": r"cancel|stop dispatch",
    "return": r"\breturn\w*|send .{0,35}back|original packaging",
    "refund": r"refund|money back|credit.*(?:card|bank)|reimburse",
    "billing": r"billing|charge[ds]?|debits?|checkout failed|payment failed|card number",
    "shipping": r"shipping|ship to|delivery|expedited|transit|postage",
    "account": r"password|sign in|login|account|membership|sessions?",
    "contact": r"reach support|support hours|contact|customer care|help desk|escalat",
}


def topics(query):
    text = query.lower()
    found = [k for k, p in TOPIC_PATTERNS.items() if re.search(p, text)]
    if "approval" in found and "refund" in found:
        found.remove("refund")
    if "international" in found and "shipping" in found:
        found.remove("shipping")
    return found


class Closed(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


class Query(Closed):
    text: str = Field(min_length=1, max_length=600)
    limit: int = Field(default=5, ge=1, le=10)
    correlation: str = Field(default_factory=lambda: uuid4().hex, pattern=r"^[a-f0-9]{32}$")


class Document(Closed):
    id: str
    topic: str
    title: str
    section: str
    version: int
    access: Literal["public", "customer", "staff", "manager"]
    tenant: int
    current: bool
    sha256: str
    text: str


class Passage(Closed):
    source: str
    text: str
    section: str | None = None
    page: int | None = None
    score: float | None = None
    rerank_score: float | None = None


class Citation(Closed):
    id: str
    source: str
    title: str
    section: str | None = None
    version: int | None = None
    page: int | None = None
    score: float | None = None
    rerank_score: float | None = None


class Evidence(Closed):
    status: Literal[
        "ok",
        "missing",
        "insufficient",
        "conflict",
        "unavailable",
        "unauthorized",
        "invalid_response",
        "timeout",
        "unsupported",
        "ambiguous",
    ]
    provider: str
    correlation: str
    elapsed_ms: float
    retrieved: int
    retries: int = 0
    passages: list[Passage] = []
    citations: list[Citation] = []

    def answer(self):
        if self.status != "ok":
            return {
                "unavailable": "The policy service is unavailable.",
                "timeout": "The policy service timed out.",
                "unauthorized": "That resource is unavailable.",
                "ambiguous": "Which store policy do you need?",
                "unsupported": "That service is outside store support.",
            }.get(self.status, "I could not verify that policy.")
        return " ".join(
            f"{p.text} [{c.title}{', ' + c.section if c.section else ''} | {c.id}]"
            for p, c in zip(self.passages, self.citations, strict=True)
        )


@lru_cache(maxsize=1)
def catalog():
    root = ROOT / "knowledge"
    docs = {}
    for name, entry in json.loads((root / "catalog.json").read_text(encoding="utf8")).items():
        raw = (root / name).read_text(encoding="utf8")
        if (
            sha256(raw.encode()).hexdigest() != entry["sha256"]
            or f"## {entry['section']}\n" not in raw
        ):
            raise ValueError("Unapproved document")
        docs[name] = Document(**entry, text=raw.strip().split("\n\n")[-1])
    return docs


def authorized(actor, public_only=False):
    visible = {
        "customer": {"public", "customer"},
        "support": {"public", "customer", "staff"},
        "manager": {"public", "customer", "staff", "manager"},
    }.get(actor.role, set())
    applicable = {}
    for name, d in catalog().items():
        if not d.current or d.tenant not in (0, actor.tenant_id) or d.access not in visible:
            continue
        if d.topic not in applicable or d.tenant:
            applicable[d.topic] = (name, d)
    return {name: d for name, d in applicable.values() if not public_only or d.access == "public"}


class RetrievalError(Exception):
    def __init__(self, kind, retries=0):
        self.kind = kind
        self.retries = retries
        super().__init__(kind)


@dataclass(frozen=True)
class Hits:
    rows: list[Passage]
    retries: int = 0


class Provider(Protocol):
    name: str

    def search(self, query: Query, scope: dict[str, Document]) -> Hits: ...
    def check_health(self) -> bool: ...
    def close(self): ...


class Synthetic:
    name = "synthetic"

    def check_health(self):
        return bool(catalog())

    def close(self):
        pass

    def search(self, query, scope):
        wanted = topics(query.text)
        rows = [
            Passage(source=name, text=d.text, section=d.section)
            for topic in wanted
            for name, d in scope.items()
            if d.topic == topic
        ]
        return Hits(rows[: query.limit])


class Fixture(Synthetic):
    name = "fixture"

    def __init__(self, rows):
        self.rows = rows

    def search(self, query, scope):
        if isinstance(self.rows, RetrievalError):
            raise self.rows
        return Hits(self.rows[: query.limit])


class FAQ(Synthetic):
    name = "local_faq"

    def search(self, query, scope):
        allowed = {d.topic for d in scope.values() if not d.tenant}
        return Hits(
            [
                Passage(source=f"faq.v1.{k}", text=_FAQ[k])
                for k in topics(query.text)
                if k in allowed and k in _FAQ
            ][: query.limit]
        )


class UnavailableTrustRAG:
    name = "trustrag"

    def check_health(self):
        return False

    def search(self, query, scope):
        raise RetrievalError("unavailable")

    def close(self):
        pass


def provider():
    name = os.getenv("RESOLVE_KNOWLEDGE_PROVIDER", "local_faq")
    if name == "local_faq":
        return FAQ()
    if name == "synthetic":
        return Synthetic()
    if name == "trustrag":
        from src.knowledge.trustrag import TrustRAG

        try:
            return TrustRAG.configured()
        except RetrievalError:
            # Preserve the configured scope and provider name even without a connection.
            return UnavailableTrustRAG()
    raise RetrievalError("unavailable")


def validate_access(engine, actor):
    with transaction(engine) as db:
        security.check_actor(db, actor, "chat" if actor.role == "customer" else "cases")


def retrieve(engine, actor: Actor, request: Query, backend: Provider):
    start = perf_counter()
    retries = count = 0

    def finish(status, rows=None, citations=None):
        return Evidence(
            status=status,
            provider=backend.name,
            elapsed_ms=round(1000 * (perf_counter() - start), 3),
            correlation=request.correlation,
            retrieved=count,
            retries=retries,
            passages=rows or [],
            citations=citations or [],
        )

    try:
        validate_access(engine, actor)
        wanted = topics(request.text)
        if not wanted:
            return finish(
                "ambiguous"
                if re.search("policy|policies|rules|terms", request.text, re.I)
                else "unsupported"
            )
        scope = authorized(actor, backend.name == "trustrag")
        if any(k not in {d.topic for d in scope.values()} for k in wanted):
            return finish("unauthorized")
        hits = backend.search(request, scope)
        validate_access(engine, actor)
        retries = hits.retries
        count = len(hits.rows)
        accepted = {}
        for hit in hits.rows:
            if isinstance(backend, FAQ):
                k = hit.source.removeprefix("faq.v1.")
                if k not in wanted or hit.text != _FAQ.get(k) or hit.source != "faq.v1." + k:
                    return finish("invalid_response")
                accepted[k] = (
                    hit,
                    Citation(id=hit.source, source=hit.source, title="Store FAQ", version=1),
                )
                continue
            doc = scope.get(hit.source)
            if not doc:
                retired = catalog().get(hit.source)
                if retired and not retired.current:
                    continue
                return finish("unauthorized")
            if doc.topic not in wanted:
                continue
            if hit.text != doc.text or hit.section != doc.section:
                return finish("conflict" if doc.topic in accepted else "insufficient")
            citation = Citation(
                id=doc.id,
                source=hit.source,
                version=doc.version,
                title=doc.title,
                section=doc.section,
                page=hit.page,
                score=hit.score,
                rerank_score=hit.rerank_score,
            )
            accepted[doc.topic] = (hit, citation)
        if not accepted:
            return finish("missing")
        if set(accepted) != set(wanted):
            return finish("insufficient")
        return finish("ok", [a for a, b in accepted.values()], [b for a, b in accepted.values()])
    except Forbidden:
        return finish("unauthorized")
    except RetrievalError as exc:
        retries = exc.retries
        return finish(exc.kind)
