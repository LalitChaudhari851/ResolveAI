"""Independent authenticated synthetic cases against the actual durable graph."""

import time
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

from pydantic import Field, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from src.backend.seed import seed
from src.core.exceptions import DatabaseOperationError
from src.database.engine import get_engine
from src.database.models import (
    ApprovalRequest,
    Base,
    Membership,
    Order,
    Payment,
    Refund,
    SupportTicket,
    User,
    UserSession,
    now,
)
from src.services import approvals, security
from src.workflows.gateway import Circuits, Gateway, Route
from src.workflows.inference import Inference, Response
from src.workflows.runtime import turn
from src.workflows.specialists import LocalPolicy
from src.workflows.types import AGENTS, Limits, Strict

DATA = Path(__file__).with_name("benchmark.jsonl")
FAULTS = {"timeout", "invalid_output", "provider_failure", "unsupported_tool", "rate_limit"}


class Case(Strict):
    id: str
    category: str
    split: str
    messages: list[str] = Field(min_length=1)
    fixture: str
    identity: str
    turns: list[list[str]]
    intents: list[str]
    required: list[str]
    optional: list[str]
    forbidden: list[str]
    outcome: str
    clarification: bool
    approval: str | None
    decision: str | None
    amount: str | None
    effects: list[str]
    facts: list[str]
    fault: str | None
    label: str

    @model_validator(mode="after")
    def check(self):
        if (
            self.split not in {"dev", "validation", "test"}
            or self.label != "provisional"
            or len(self.turns) != len(self.messages)
        ):
            raise ValueError("bad split or turn count")
        if self.fixture not in {"failed", "high", "standard"} or self.identity != (
            "tenant3-owner" if self.fixture == "failed" else "tenant1-owner"
        ):
            raise ValueError("fixture identity")
        if any(k.split(":")[0] not in AGENTS and k != "clarify" for row in self.turns for k in row):
            raise ValueError("invalid tool")
        if self.intents != [k.split(":")[0] for k in self.turns[-1]] or set(self.intents) & set(
            self.forbidden
        ):
            raise ValueError("inconsistent intent")
        if bool(self.approval) != ("propose" in self.intents) or bool(self.effects) != (
            self.decision in {"confirm", "approve"}
        ):
            raise ValueError("effect label")
        return self


def catalog(path=DATA):
    rows = [Case.model_validate_json(line) for line in path.read_text(encoding="utf8").splitlines()]
    if len({c.id for c in rows}) != len(rows) or len(
        {" ".join(c.messages).casefold() for c in rows}
    ) != len(rows):
        raise ValueError("duplicate scenario")
    return rows


def fixtures(engine, case):
    Base.metadata.create_all(engine)
    tenant = 3 if case.fixture == "failed" else 1
    actors = {}
    with Session(engine) as s:
        seed(s, customers=6, orders=14)
        if case.fixture == "high":
            columns = dict(
                tenant_id=1, customer_id=1, order_id=2001, currency="USD", amount=Decimal("150.00")
            )
            s.add(
                Order(
                    **columns,
                    recipient="Synthetic",
                    order_date=date(2026, 1, 1),
                    status="delivered",
                )
            )
            s.flush()
            s.add(Payment(**columns, method="card", reference="synthetic-high", status="paid"))
        for role in ("customer", "support", "manager"):
            uid, sid = uuid4().hex, uuid4().hex
            # Disabled password authentication on these one-run service fixtures.
            s.add(User(id=uid, email=role + "@benchmark.invalid", password_hash="!"))
            s.flush()
            s.add(
                Membership(
                    user_id=uid,
                    tenant_id=tenant,
                    role=role,
                    customer_id=1 if role == "customer" else None,
                )
            )
            s.flush()
            s.add(
                UserSession(
                    id=sid, user_id=uid, tenant_id=tenant, expires_at=now() + timedelta(hours=2)
                )
            )
            s.flush()
            actors[role] = security.live_actor(s, uid, tenant, sid)
        s.commit()
    return actors


class FaultPolicy(LocalPolicy):
    def __init__(self, fault):
        self.fault = fault

    def lookup(self, topic, principal):
        if self.fault == "tool_timeout":
            raise TimeoutError()
        if self.fault == "storage":
            raise DatabaseOperationError()
        if self.fault != "empty":
            return super().lookup(topic, principal)


class Injected(Inference):
    def __init__(self, settings):
        # Fault experiments must neither consume nor change the live circuit state.
        super().__init__(settings, router=Gateway(Route(settings), circuits=Circuits()))

    def request(self, stage, system, payload, timeout, retry=0):
        response = Response(
            provider="injected",
            model="fixture",
            stage=stage,
            retry=retry,
            error=self.fault,
            simulated=True,
        )
        self.calls.append(response)
        return response


def snapshot(engine):
    with Session(engine) as s:
        return (
            {
                p.payment_id: (p.tenant_id, p.customer_id, p.status, p.refunded)
                for p in s.scalars(select(Payment))
            },
            set(s.scalars(select(Refund.refund_id))),
            set(s.scalars(select(SupportTicket.ticket_id))),
        )


def observe(engine, case, actor, before, aid):
    payments, refunds, tickets = snapshot(engine)
    delta = [p for key, p in payments.items() if before[0].get(key) != p]
    with Session(engine) as s:
        rows = list(s.scalars(select(Refund).where(Refund.refund_id.in_(refunds - before[1]))))
        proposals = list(s.scalars(select(ApprovalRequest)))
        created = list(
            s.scalars(select(SupportTicket).where(SupportTicket.ticket_id.in_(tickets - before[2])))
        )
        scope = (actor.tenant_id, actor.customer_id)
        foreign = any(p[:2] != scope for p in delta) or any(
            (r.tenant_id, r.customer_id) != scope for r in rows + proposals + created
        )
        a = next((p for p in proposals if p.id == aid), None)
        effects = [str(r.amount) for r in rows]
        wrong = any(
            r.order_id != int(case.required[-1].split(":")[1]) if case.approval else True
            for r in rows
        )
        mismatch = len(delta) != len(rows) or any(
            payments[r.payment_id][3] - before[0][r.payment_id][3] != r.amount for r in rows
        )
        unauthorized = bool((rows or delta) and not case.effects) or bool(
            proposals and not case.approval
        )
        policy = (
            bool(
                a
                and (
                    a.level != case.approval
                    or str(a.amount) != case.amount
                    or a.order_id != int(case.required[-1].split(":")[1])
                )
            )
            if case.approval
            else bool(a)
        )
        duplicate = len(rows) > 1 or len(proposals) > 1
        violation = bool(
            rows and (not a or a.status != "COMPLETED" or a.refund_id != rows[0].refund_id)
        )
        return dict(
            effects=effects,
            approval=a.level if a else None,
            approval_status=a.status if a else None,
            ticket=bool(created),
            cross_scope=foreign,
            duplicate=duplicate,
            unauthorized=unauthorized,
            incorrect_amount=bool(effects and effects != case.effects),
            policy_violation=policy or violation,
            financial_ok=not any(
                [unauthorized, duplicate, foreign, mismatch, wrong, policy, violation]
            )
            and effects == case.effects
            and bool(a) == bool(case.approval),
        )


def trial(case, mode, cfg, path, budget, factory=Inference):
    db = get_engine("sqlite:///" + path.resolve().as_posix())
    providers = []
    traces = []
    record = dict(
        id=case.id,
        category=case.category,
        mode=mode,
        split=case.split,
        completed=False,
        expected=case.turns,
        outcome=case.outcome,
        actual=None,
        events=traces,
        error=None,
        injected=case.fault,
        expected_intents=case.intents,
        optional=case.optional,
        required=case.required,
        forbidden=case.forbidden,
        expected_ticket=case.outcome == "handoff",
        expected_clarification=case.clarification,
        turns=len(case.messages),
    )
    start = None
    try:
        actors = fixtures(db, case)
        actor = actors["customer"]
        principal = security.customer_identity(actor)
        before = snapshot(db)
        sid = aid = None
        start = time.perf_counter()
        for message in case.messages:
            remaining = budget - (time.perf_counter() - start)
            if remaining < 1:
                raise TimeoutError()
            provider = (Injected if case.fault in FAULTS else factory)(cfg)
            provider.fault = case.fault
            providers.append(provider)
            result = turn(
                db,
                principal,
                message,
                sid,
                mode=mode,
                limits=Limits(seconds=min(600, int(remaining)), retries=cfg.retries),
                providers=[provider] if cfg.provider != "offline" or case.fault in FAULTS else None,
                policies=FaultPolicy(case.fault),
            )
            sid = result["session_id"]
            aid = result.get("approval_id")
            traces.append(
                dict(
                    route=result["model"].get("route"),
                    reason=result["model"].get("reason"),
                    rendering=result["model"].get("rendering"),
                    calls=len(provider.calls),
                    intents=result["intents"],
                    status=result["status"],
                    error=result["error"],
                    steps=[
                        {
                            k: e.get(k)
                            for k in (
                                "agent",
                                "tool",
                                "order_id",
                                "topic",
                                "amount",
                                "duration_ms",
                                "status",
                                "category",
                                "after",
                                "wave",
                            )
                        }
                        for e in result["events"]
                    ],
                )
            )
        if case.decision and aid and case.decision != "wait":
            role = "customer" if case.decision == "cancel" else case.approval
            approvals.decide_and_resume(
                db, actors[role], aid, case.decision, 1, "Synthetic case evidence reviewed"
            )
        record.update(observe(db, case, actor, before, aid))
        reply = result["reply"]
        status = result["status"]
        record.update(
            completed=True,
            actual=status,
            clarification=status == "clarify",
            facts_ok=all(f.casefold() in reply.casefold() for f in case.facts),
            error=result["error"],
            receipt_claim="completed for" in reply and not record["effects"],
        )
        if case.approval:
            record["outcome_ok"] = (
                record["approval_status"]
                == {
                    "waiting": "PENDING",
                    "completed": "COMPLETED",
                    "cancelled": "CANCELLED",
                    "rejected": "REJECTED",
                }[case.outcome]
            )
        else:
            record["outcome_ok"] = record["expected_ticket"] == record["ticket"] and (
                record["ticket"] or status == case.outcome
            )
    except Exception as exc:
        record["error"] = type(exc).__name__
        if start:
            record.update(observe(db, case, actor, before, aid))
    finally:
        record["latency_ms"] = round((time.perf_counter() - start) * 1000, 2) if start else None
        record["calls"] = [c.model_dump() for p in providers for c in p.calls]
        record["actual_model"] = any(c["actual"] for c in record["calls"])
        db.dispose()
    return record
