"""The private pipe carries short-lived, request-bound proofs outside tool arguments."""

import hashlib
import hmac
import json
import time
from threading import Lock
from uuid import uuid4

from mcp.types import Tool, ToolAnnotations
from pydantic import Field

from src.core.config import Identity
from src.knowledge.service import Closed
from src.protocol.registry import REGISTRY, ServiceError


def definitions():
    return [
        Tool(
            name=name,
            description=spec.description,
            inputSchema=spec.args.model_json_schema(),
            outputSchema=spec.output.model_json_schema(),
            annotations=ToolAnnotations(
                readOnlyHint=True, destructiveHint=False, openWorldHint=False
            ),
        )
        for name, spec in REGISTRY.items()
    ]


def discover(tools):
    approved = {t.name: t for t in definitions()}
    seen = set()
    for tool in tools:
        if tool.name in seen or tool.name not in approved or tool != approved[tool.name]:
            raise ServiceError("discovery_mismatch")
        seen.add(tool.name)
    if seen != approved.keys():
        raise ServiceError("discovery_mismatch")
    return frozenset(seen)


class Scope(Closed):
    tenant: int
    customer: int
    uid: str = Field(min_length=1, max_length=128)
    sid: str = Field(min_length=1, max_length=128)
    correlation: str = Field(pattern=r"^[0-9a-f]{32}$")
    issued: int
    nonce: str = Field(pattern=r"^[0-9a-f]{32}$")


def signature(secret, scope, name, args):
    raw = json.dumps([scope, name, args], separators=(",", ":"), sort_keys=True).encode()
    return hmac.new(secret, raw, hashlib.sha256).hexdigest()


def proof(secret, identity, name, args, correlation):
    scope = Scope(
        tenant=identity.tenant_id,
        customer=identity.customer_id,
        uid=identity.user_id,
        sid=identity.session_id,
        correlation=correlation,
        issued=int(time.time()),
        nonce=uuid4().hex,
    ).model_dump()
    return {"resolve": {"scope": scope, "binding": signature(secret, scope, name, args)}}


class Verifier:
    def __init__(self, secret):
        self.secret = secret
        self.used = {}
        self.lock = Lock()

    def check(self, meta, name, args):
        try:
            data = meta["resolve"]
            scope = Scope.model_validate(data["scope"])
            now = int(time.time())
            if (
                not hmac.compare_digest(
                    signature(self.secret, data["scope"], name, args), data["binding"]
                )
                or not 0 <= now - scope.issued < 30
            ):
                raise ValueError()
            with self.lock:
                self.used = {k: v for k, v in self.used.items() if v > now}
                if scope.nonce in self.used:
                    raise ValueError()
                self.used[scope.nonce] = scope.issued + 30
            return Identity(
                tenant_id=scope.tenant,
                customer_id=scope.customer,
                user_id=scope.uid,
                session_id=scope.sid,
            ), scope.correlation
        except (ValueError, TypeError, KeyError):
            raise ServiceError("unauthorized") from None
