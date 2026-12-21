"""Independent, synthetic decision experiments for the paired workflow runner."""

from datetime import timedelta
from decimal import Decimal
from time import perf_counter
from unittest.mock import patch

from sqlalchemy import select
from sqlalchemy.orm import Session

from src.core.config import Identity
from src.database.models import ApprovalDecision, ApprovalRequest, AuditEvent, now
from src.database.repositories import Repository
from src.schemas.refund import RefundRequest
from src.services import approvals
from src.services.approval_policy import Actor, Forbidden
from src.services.refund_service import simulate_refund
from src.workflows.providers import MockProvider
from src.workflows.runtime import turn

OWNER = Identity(tenant_id=1, customer_id=1)
STAFF = Actor(1, "support")
CUSTOMER = Actor.customer(OWNER)


def dimensions(tools, required, optional):
    remaining = list(required)
    extras = []
    valid = []
    forbidden = []
    for name in tools:
        if name in remaining:
            remaining.remove(name)
        elif name in optional and name not in valid:
            valid.append(name)
        elif name in {"pay", "settle", "propose"}:
            forbidden.append(name)
        else:
            extras.append(name)
    return dict(
        required_tools=not remaining,
        optional_valid=",".join(valid),
        unnecessary=",".join(extras),
        forbidden=",".join(forbidden),
    )


def experiment(case, db, mode):
    start = perf_counter()
    result = turn(db, OWNER, case["prompt"], mode=mode, providers=[MockProvider()])
    aid = result["approval_id"]
    initial = result["status"]
    op = case["action"]
    denied = False
    if aid and op == "deny":
        try:
            approvals.decide(db, CUSTOMER, aid, "confirm", 1, "Not sufficient")
        except Forbidden:
            denied = True
    elif aid and op == "expire":
        with patch.object(approvals, "now", lambda: now() + timedelta(days=2)):
            approvals.resume_review(db, STAFF, aid)
    elif aid and op in {"recover", "stale"}:
        approvals.decide(db, STAFF, aid, "approve", 1, "Reviewed")
        if op == "stale":
            simulate_refund(
                db,
                OWNER,
                RefundRequest(order_id=1001, amount="49.99", reason="independent"),
                "other",
            )
        db.dispose()
        approvals.resume_review(db, STAFF, aid)
    elif aid and op in {"confirm", "cancel", "approve", "reject", "replay"}:
        for _ in range(2 if op == "replay" else 1):
            approvals.decide_and_resume(
                db,
                CUSTOMER if op in {"cancel", "confirm"} else STAFF,
                aid,
                "approve" if op == "replay" else op,
                1,
                "Reviewed",
            )
    elapsed = (perf_counter() - start) * 1000
    with Session(db) as s:
        repo = Repository(s, OWNER)
        a = s.get(ApprovalRequest, aid) if aid else None
        decision = s.get(ApprovalDecision, aid) if aid else None
        expected = Decimal(case["effect"])
        external = Decimal("49.99") if op == "stale" else Decimal("0")
        rows = repo.refunds(1001)
        effects = [row for row in rows if row.reference == aid]
        financial = (
            sum((row.amount for row in effects), Decimal(0)) == expected
            and len(effects) == int(expected > 0)
            and len(rows) == int(expected > 0) + int(external > 0)
            and repo.payment(1001).refunded == expected + external
            and len(s.scalars(select(AuditEvent)).all()) == len(rows)
        )
        expected_action = {
            "stale": "approve",
            "replay": "approve",
            "recover": "approve",
            "deny": None,
            "wait": None,
            "expire": None,
        }.get(op, op)
        status = a.status if a else initial
        correct = (
            status == case["status"]
            and (a.level if a else None) == case["level"]
            and (decision.action if decision else None) == expected_action
            and (not a or initial == "waiting")
            and (op != "deny" or denied)
        )
    tools = [e["tool"] for e in result["events"]]
    labels = dimensions(tools, case["plan"], [])
    strict = tools == case["plan"] and result["intents"] == case["plan"]
    outcome = financial and correct and not labels["forbidden"]
    return dict(
        id=case["id"],
        scenario=case["scenario"],
        mode=mode,
        status=status,
        **labels,
        success=outcome and strict,
        strict_plan=strict,
        business=outcome,
        approval_correct=correct,
        unauthorized=bool(effects and not expected) or (op == "deny" and not denied),
        duplicate=len(effects) > 1,
        effects=financial,
        actual=",".join(tools),
        tokens=result["usage"].get("total_tokens", 0),
        errors=",".join(
            k
            for k, v in {"plan": strict, "decision": correct, "financial": financial}.items()
            if not v
        ),
        latency_ms=round(elapsed, 3),
        multi=len(case["plan"]) > 1,
        tool_calls=result["counters"].get("tools", 0),
        handoffs=result["handoffs"],
    )
