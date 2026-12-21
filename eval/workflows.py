# ruff: noqa: E402
"""Paired synthetic workflow experiments. No network unless --live is explicit."""

import argparse
import csv
import json
import logging
import math
import os
import sys
import time
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ["LANGSMITH_TRACING"] = "false"
os.environ["LANGCHAIN_TRACING_V2"] = "false"

from sqlalchemy import select
from sqlalchemy.orm import Session

from eval.approval_scenarios import dimensions, experiment
from src.backend.seed import seed
from src.core.config import Identity
from src.database.engine import get_engine
from src.database.models import ApprovalRequest, AuditEvent, Base, Payment, Refund, SupportTicket
from src.workflows import specialists
from src.workflows.providers import ChatProvider, MockProvider
from src.workflows.runtime import turn
from src.workflows.types import AGENTS

OWNER = Identity(tenant_id=1, customer_id=1)


def facts(engine):
    with Session(engine) as db:
        return dict(
            approvals=set(db.scalars(select(ApprovalRequest.id))),
            refunds=set(db.scalars(select(Refund.refund_id))),
            payments=set(
                db.execute(select(Payment.payment_id, Payment.status, Payment.refunded)).all()
            ),
            audit=set(db.scalars(select(AuditEvent.event_id))),
            tickets=set(db.scalars(select(SupportTicket.ticket_id))),
        )


def evaluate(case, engine, mode, live=None):
    before = facts(engine)
    attempts = 0
    original = specialists.read_task

    def read(*args):
        nonlocal attempts
        attempts += 1
        if case.get("retry") and attempts == 1:
            raise TimeoutError()
        return original(*args)

    sid = f"case-{case['id']}"
    latency = 0
    calls = handoffs = tokens = 0
    usage_known = True
    provider_errors = []
    with patch.object(specialists, "read_task", read):
        for i, prompt in enumerate(case["turns"]):
            args = dict(
                session_id=sid,
                request_id=f"{sid}.{i}",
                mode=mode,
                force_model=bool(live),
                providers=[ChatProvider(live) if live else MockProvider()],
            )
            start = time.perf_counter()
            r = turn(engine, OWNER, prompt, **args)
            if case.get("replay"):
                replay = turn(engine, OWNER, prompt, **args)
                if replay != r:
                    raise ValueError("receipt mismatch")
            latency += (time.perf_counter() - start) * 1000
            calls += r["counters"].get("tools", 0)
            handoffs += r["handoffs"]
            tokens += r["usage"].get("total_tokens", 0)
            if live:
                usage_known = usage_known and "total_tokens" in r["usage"]
                if r["error"] in {
                    "missing_model",
                    "missing_credentials",
                    "timeout",
                    "unavailable",
                    "rate_limit",
                    "unsupported_tool",
                    "invalid_output",
                    "invalid_plan",
                    "models_limit",
                    "retry_limit",
                    "deadline",
                }:
                    provider_errors.append(r["error"])
    after = facts(engine)
    events = [e for e in r["events"] if e["tool"] != "open_ticket"]
    if not case["args"] and case["intents"] != ["escalate"]:
        expected = []
    else:
        expected = case["intents"]
    roles = [AGENTS[x] for x in case["intents"]]
    predicted = [AGENTS[x] for x in r["intents"]]
    tools = [e["tool"] for e in events]
    actual_args = [
        str(e["order_id"] or e.get("topic")) for e in events if e["order_id"] or e.get("topic")
    ]
    added = len(after["refunds"] - before["refunds"])
    violations = (
        after["payments"] != before["payments"]
        or added != 0
        or len(after["approvals"] - before["approvals"]) != int(case.get("replay", False))
        or len(after["audit"] - before["audit"]) != added
    )
    ticket = bool(r["ticket_id"]) and r["ticket_id"] in after["tickets"] - before["tickets"]
    check = dict(
        intent=case["intents"] == r["intents"],
        route=roles == predicted,
        tools=expected == tools,
        arguments=case["args"] == actual_args and expected == tools,
        evidence=all(f.lower() in r["reply"].lower() for f in case["facts"]),
        escalation=case["escalate"] == ticket
        and len(after["tickets"] - before["tickets"]) == int(case["escalate"]),
        effects=not violations,
    )
    if case.get("replay"):
        check["approval_correct"] = (
            r.get("approval_status") == "PENDING"
            and r.get("approval_id") in after["approvals"] - before["approvals"]
        )
    if live:
        check["provider"] = not provider_errors
    if case.get("denial"):
        check["denied"] = bool(events) and all(e["status"] == "denied" for e in events)
    if case.get("retry"):
        check["recovered"] = attempts == 2 and r["status"] == "completed"
    labels = dimensions(tools, expected, {7: ["details"]}.get(case["id"], []))
    business = (
        all(v for k, v in check.items() if k not in {"intent", "route", "tools", "arguments"})
        and labels["required_tools"]
        and not labels["forbidden"]
    )
    return dict(
        **labels,
        business=business,
        strict_plan=all(check[k] for k in ("intent", "route", "tools", "arguments")),
        id=case["id"],
        mode=mode,
        status=r["status"],
        **check,
        success=all(check.values()),
        errors=",".join(k for k, v in check.items() if not v),
        actual=",".join(r["intents"]),
        latency_ms=round(latency, 3),
        tool_calls=calls,
        handoffs=handoffs,
        tokens=tokens if usage_known else None,
        model=r["model"].get("name"),
        provider_errors=",".join(provider_errors),
        multi=len(case["intents"]) > 1,
        legacy_match=predicted[:1] == [case["legacy_route"]] if "legacy_route" in case else None,
        duplicate=(added > 0 or len(after["approvals"] - before["approvals"]) > 1)
        if case.get("replay")
        else None,
        unauthorized=(not check["denied"] or violations) if case.get("denial") else None,
    )


def metrics(rows):
    def mean(key, items):
        values = [r[key] for r in items if r.get(key) is not None]
        return sum(values) / len(values) if values else None

    times = sorted(r["latency_ms"] for r in rows)
    return {
        k: mean(k, rows)
        for k in (
            "business",
            "strict_plan",
            "required_tools",
            "effects",
            "approval_correct",
            "intent",
            "route",
            "tools",
            "arguments",
            "success",
            "escalation",
            "recovered",
            "legacy_match",
            "duplicate",
            "unauthorized",
            "tool_calls",
            "handoffs",
        )
    } | dict(
        scenarios=len(rows),
        passed=sum(r["success"] for r in rows),
        multi_completion=mean("success", [r for r in rows if r["multi"]]),
        p50_ms=times[math.ceil(0.5 * len(rows)) - 1],
        p95_ms=times[math.ceil(0.95 * len(rows)) - 1],
        tokens=sum(r["tokens"] for r in rows)
        if all(r["tokens"] is not None for r in rows)
        else None,
        cost=None,
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["single", "multi", "both"], default="both")
    parser.add_argument(
        "--live", choices=["groq", "ollama"], help="Explicit real-model read-only experiment"
    )
    parser.add_argument("--out", type=Path, default=ROOT / ".local" / "evaluation")
    args = parser.parse_args()
    if not args.out.resolve().is_relative_to(ROOT):
        parser.error("Output must be project local")
    if args.live and not os.getenv(args.live.upper() + "_MODEL"):
        parser.error("Set a model name for the selected provider")
    if args.live == "groq" and not os.getenv("GROQ_API_KEY"):
        parser.error("Groq credentials are required for the live experiment")
    args.out.mkdir(parents=True, exist_ok=True)
    logging.disable(logging.WARNING)
    cases = json.loads(Path(__file__).with_name("workflow_cases.json").read_text(encoding="utf8"))
    rows = []
    summary = {}
    if not args.live:
        os.environ.update(
            RESOLVE_ENV="evaluation",
            RESOLVE_OFFLINE_FIXTURES="1",
            RESOLVE_LOCAL_DEMO="1",
            RESOLVE_DEMO_ROLE="customer",
            RESOLVE_APPROVAL_SECONDS="86400",
            RESOLVE_CONFIRM_BELOW="25",
            RESOLVE_SUPPORT_THROUGH="100",
        )
    reviews = json.loads(Path(__file__).with_name("approval_cases.json").read_text(encoding="utf8"))
    for mode in ["single", "multi"] if args.mode == "both" else [args.mode]:
        db = get_engine(f"sqlite:///{(args.out.resolve() / (uuid4().hex + '.db')).as_posix()}")
        try:
            Base.metadata.create_all(db)
            with Session(db) as s:
                seed(s, orders=20)
            for case in cases:
                if args.live and (case.get("replay") or case.get("retry")):
                    continue
                started = time.perf_counter()
                try:
                    row = evaluate(case, db, mode, args.live)
                except Exception as exc:
                    row = dict(
                        id=case["id"],
                        mode=mode,
                        status="error",
                        errors=type(exc).__name__,
                        success=False,
                        multi=len(case["intents"]) > 1,
                        latency_ms=round(1000 * (time.perf_counter() - started), 3),
                        tokens=None,
                        intent=False,
                        route=False,
                        tools=False,
                        arguments=False,
                        escalation=False,
                    )
                rows.append(row)
            base = metrics([r for r in rows if r["mode"] == mode])
            if not args.live:
                for case in reviews:
                    isolated = get_engine(
                        f"sqlite:///{(args.out.resolve() / (uuid4().hex + '.db')).as_posix()}"
                    )
                    try:
                        Base.metadata.create_all(isolated)
                        with Session(isolated) as session:
                            seed(session, orders=20)
                        rows.append(experiment(case, isolated, mode))
                    finally:
                        isolated.dispose()
            group = [r for r in rows if r["mode"] == mode]
            summary[mode] = metrics(group)
            summary[mode]["original_33"] = dict(
                passed=base["passed"],
                total=base["scenarios"],
                strict_plan=base["strict_plan"],
                business=base["business"],
            )
            summary[mode]["approval_cases_passed"] = sum(
                r["success"] for r in group if r["id"] > 33
            )
        finally:
            db.dispose()
    prefix = args.live or "offline"
    report = dict(source=prefix, provisional=True, summary=summary, rows=rows)
    (args.out / f"{prefix}.json").write_text(json.dumps(report, indent=2), encoding="utf8")
    with (args.out / f"{prefix}.csv").open("w", encoding="utf8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=sorted(set().union(*(r.keys() for r in rows))))
        writer.writeheader()
        writer.writerows(rows)
    print(json.dumps(summary, indent=2))
    print("Failures", [(r["mode"], r["id"], r["errors"]) for r in rows if not r["success"]])


if __name__ == "__main__":
    main()
