"""Closed vocabulary. The planner can propose reads, never a money operation."""

import os
from typing import Annotated, Literal, TypedDict

from pydantic import BaseModel, ConfigDict, Field, model_validator

Mode = Literal["single", "multi"]
Read = Literal[
    "status",
    "track",
    "details",
    "history",
    "investigate",
    "cancel",
    "eligibility",
    "refund_status",
    "return",
    "replacement",
    "payment",
    "reconcile",
    "transactions",
    "policy",
    "escalate",
]
Tool = Literal[
    "status",
    "track",
    "details",
    "history",
    "investigate",
    "cancel",
    "eligibility",
    "refund_status",
    "return",
    "replacement",
    "payment",
    "reconcile",
    "transactions",
    "policy",
    "escalate",
    "propose",
    "settle",
    "pay",
]
TOPICS = Literal["shipping", "return", "refund", "cancel", "contact", "unknown"]
AGENTS = {
    **dict.fromkeys(["status", "track", "details", "history", "investigate", "cancel"], "order"),
    **dict.fromkeys(
        ["eligibility", "refund_status", "return", "replacement", "propose", "settle"], "refund"
    ),
    **dict.fromkeys(["payment", "transactions", "reconcile", "pay"], "payment"),
    "policy": "faq",
    "escalate": "escalate",
}
WRITES = {"propose", "settle", "pay"}
GLOBAL = {"policy", "history", "escalate"}


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Limits(Strict):
    iterations: int = Field(default=5, ge=1, le=30)
    models: int = Field(default=10, ge=0, le=30)
    tools: int = Field(default=15, ge=0, le=60)
    retries: int = Field(default=2, ge=0, le=5)
    seconds: int = Field(default=60, ge=1, le=600)
    history: int = Field(default=12, ge=1, le=60)
    chars: int = Field(default=6000, ge=64, le=30000)
    snapshots: int = Field(default=3, ge=1, le=20)

    @classmethod
    def configured(cls):
        return cls(
            **{
                k: int(os.environ["RESOLVE_MAX_" + k.upper()])
                for k in cls.model_fields
                if "RESOLVE_MAX_" + k.upper() in os.environ
            }
        )


class Choice(Strict):
    tool: Read
    order_id: int | None = Field(default=None, gt=0, le=2147483647)
    topic: TOPICS | None = None


class Proposed(Strict):
    tasks: list[Choice] = Field(min_length=1, max_length=8)


class Task(Choice):
    topic: (
        TOPICS
        | Literal[
            "international",
            "warranty",
            "damage",
            "billing",
            "account",
            "privacy",
            "approval",
            "replacement",
        ]
        | None
    ) = None
    tool: Tool
    amount: str | None = None
    method: Literal["card", "paypal"] | None = None
    after: list[int] = Field(default_factory=list)

    @property
    def agent(self):
        return AGENTS[self.tool]

    @model_validator(mode="after")
    def validate_args(self):
        if (self.tool == "policy") != (self.topic is not None) or (
            self.tool in GLOBAL and self.order_id
        ):
            raise ValueError("incorrect argument scope")
        if self.amount is not None and self.tool not in {"propose", "settle"}:
            raise ValueError("unexpected amount")
        if (self.tool == "pay") != (self.method is not None):
            raise ValueError("unexpected payment method")
        return self


class RefundDraft(Strict):
    refund_order: int | None = Field(default=None, gt=0, le=999999999)
    refund_amount: str | None = Field(default=None, pattern=r"^[0-9]{1,12}\.[0-9]{2}$")
    reason: Literal["damage", "dispute"] | None = None
    choosing_order: bool = False


class Plan(Strict):
    tasks: list[Task] = Field(max_length=12)
    question: str | None = None
    refund_draft: RefundDraft | None = None
    refund_choice: bool = False
    loose_detail: dict | None = None

    @model_validator(mode="after")
    def validate_plan(self):
        if self.refund_choice and (
            self.question
            or not self.tasks
            or self.tasks[0].tool != "eligibility"
            or any(t.tool in WRITES for t in self.tasks)
        ):
            raise ValueError("a refund choice requires read-only eligibility")
        if self.loose_detail and (self.tasks or not self.question or self.refund_draft):
            raise ValueError("a detail alone cannot perform actions")
        if self.refund_draft is not None and (self.tasks or not self.question):
            raise ValueError("refund clarification cannot perform actions")
        seen = set()
        for i, t in enumerate(self.tasks):
            signature = (t.tool, t.order_id, t.topic)
            if signature in seen or any(index < 0 or index >= i for index in t.after):
                raise ValueError("duplicate or cyclic plan")
            seen.add(signature)
            if t.tool not in GLOBAL and not t.order_id and not self.question:
                raise ValueError("missing reference")
        if sum(t.tool in WRITES for t in self.tasks) > 1:
            raise ValueError("ambiguous financial command")
        return self


class Result(Strict):
    index: int
    wave: int | None = None
    task: Task
    agent: str
    status: Literal["ok", "denied", "failed", "insufficient", "blocked"]
    data: dict = Field(default_factory=dict)
    evidence: list[str] = Field(default_factory=list)
    category: str | None = None
    retries: int = 0
    duration_ms: float = 0.0
    telemetry: dict = Field(default_factory=dict)


def merge_results(previous: list, updates: list):
    by_id = {r["index"]: r for r in previous}
    for result in updates:
        i = result["index"]
        if i in by_id and by_id[i] != result:
            raise ValueError("conflicting branch output")
        by_id[i] = result
    return [by_id[i] for i in sorted(by_id)]


class State(TypedDict, total=False):
    approval_id: str | None
    approval_status: str | None
    receipt: dict | None
    workflow_id: str
    request_id: str
    conversation_id: str
    tenant_id: int
    customer_id: int
    mode: Mode
    message: str
    history: list[dict]
    last_order: int | None
    awaiting: list[dict]
    awaiting_refund: dict | None
    refund_draft: dict | None
    loose_detail: dict | None
    awaiting_detail: dict | None
    refund_choice: bool
    reply_bound: bool
    other_order: int | None
    single_order: int | None
    revision: dict | None
    plan: list[dict]
    intents: list[str]
    pending: list[int]
    ready: list[int]
    results: Annotated[list[dict], merge_results]
    question: str | None
    error: str | None
    status: str
    iteration: int
    remaining: dict
    model: dict
    usage: dict
    ticket_ms: float
    ticket_id: int | None
    reply: str
    events: list[dict]
    latency_ms: float
    retries: int
