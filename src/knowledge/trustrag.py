"""TrustRAG /query. Discard generated prose, accept only approved source passages."""

import os
import re
import time
from urllib.parse import urlsplit

import httpx
from pydantic import BaseModel, Field, ValidationError

from src.knowledge.service import Closed, Hits, Passage, RetrievalError


class Search(Closed):
    q: str = Field(min_length=1, max_length=8000)
    candidate_limit: int = Field(ge=1, le=100)
    return_trace: bool = False


class QueryResult(BaseModel):
    outcome: str
    sources: list[str] = Field(max_length=100)


class TrustRAG:
    name = "trustrag"

    def __init__(self, url, key, *, timeout=4.0, limit=5, retries=1, transport=None):
        local = urlsplit(url)
        if (
            local.scheme != "http"
            or local.hostname not in ("127.0.0.1", "::1")
            or local.username is not None
            or local.password is not None
            or local.path not in ("", "/")
            or local.query
            or local.fragment
            or not key.strip()
            or not 0 < timeout <= 30
            or not 1 <= limit <= 10
            or retries not in (0, 1, 2)
        ):
            raise RetrievalError("unavailable")
        self.http = httpx.Client(
            base_url=url,
            headers={"X-API-Key": key},
            timeout=timeout,
            transport=transport,
            trust_env=False,
            follow_redirects=False,
        )
        self.limit = limit
        self.retries = retries
        self.timeout = timeout

    @classmethod
    def configured(cls):
        if os.getenv("TRUSTRAG_ISOLATED_LOCAL") != "1":
            raise RetrievalError("unavailable")
        try:
            return cls(
                os.getenv("TRUSTRAG_BASE_URL", ""),
                os.getenv("TRUSTRAG_API_KEY", ""),
                timeout=float(os.getenv("TRUSTRAG_TIMEOUT_SECONDS", "4")),
                limit=int(os.getenv("TRUSTRAG_TOP_K", "5")),
                retries=int(os.getenv("TRUSTRAG_RETRIES", "1")),
            )
        except (ValueError, httpx.InvalidURL):
            raise RetrievalError("unavailable") from None

    def close(self):
        self.http.close()

    def check_health(self):
        try:
            response = self.http.get("/ready")
            return response.status_code == 200 and response.json() == {"status": "ready"}
        except (ValueError, httpx.HTTPError):
            return False

    def search(self, query, scope):
        # Only canonical approved public topics are transmitted, never a customer message.
        from src.knowledge.service import topics

        requested = topics(query.text)
        allowed = {
            d.topic: d.title for d in scope.values() if d.access == "public" and not d.tenant
        }
        if not requested or any(t not in allowed for t in requested):
            raise RetrievalError("unauthorized")
        limit = min(query.limit, self.limit)
        body = Search(
            q="Store policy for " + " and ".join(allowed[k] for k in requested),
            candidate_limit=limit,
        )
        for attempt in range(self.retries + 1):
            try:
                with self.http.stream(
                    "POST",
                    "/query",
                    json=body.model_dump(),
                    headers={"X-Request-ID": query.correlation},
                ) as resp:
                    if resp.status_code in (401, 403):
                        raise RetrievalError("unauthorized", attempt)
                    if resp.status_code != 200:
                        raise RetrievalError("unavailable", attempt)
                    buf = bytearray()
                    for chunk in resp.iter_bytes():
                        buf.extend(chunk)
                        if len(buf) > 512000:
                            raise RetrievalError("invalid_response", attempt)
                result = QueryResult.model_validate_json(bytes(buf), strict=True)
                if result.outcome == "insufficient_evidence":
                    return Hits([], attempt)
                if result.outcome == "policy_refusal":
                    raise RetrievalError("unauthorized", attempt)
                if result.outcome != "generated":
                    raise RetrievalError("invalid_response", attempt)
                rows = []
                for source in result.sources[:limit]:
                    match = re.fullmatch(
                        r"\[Source: ([^\n|]+) \| Section: ([^\n\]]+)\]\n(.+)", source, re.S
                    )
                    if not match:
                        raise RetrievalError("invalid_response", attempt)
                    name, section, content = match.groups()
                    doc = scope.get(name)
                    if not doc or doc.access != "public":
                        raise RetrievalError("unauthorized", attempt)
                    if doc.section != section or doc.text not in content.splitlines():
                        raise RetrievalError("insufficient", attempt)
                    rows.append(Passage(source=name, section=section, text=doc.text))
                return Hits(rows, attempt)
            except httpx.ConnectError:
                if attempt == self.retries:
                    raise RetrievalError("unavailable", attempt) from None
                time.sleep(0.05 * (attempt + 1))
            except httpx.TimeoutException:
                raise RetrievalError("timeout", attempt) from None
            except httpx.HTTPError:
                raise RetrievalError("unavailable", attempt) from None
            except (ValidationError, ValueError):
                raise RetrievalError("invalid_response", attempt) from None
