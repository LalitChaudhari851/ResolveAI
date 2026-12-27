"""One durable session and workflow path shared by HTTP, Streamlit and evaluation."""

import logging
import os
from contextvars import ContextVar
from hashlib import sha256
from uuid import uuid4

from langchain_core.messages import AIMessage, HumanMessage

from src.core.exceptions import BusinessError, InvalidRequestError, OrchestrationError
from src.services.chat import public_trace, safe_reply, safe_text
from src.tools import tool_scope
from src.workflows import storage
from src.workflows.graph import Runner
from src.workflows.providers import configured
from src.workflows.types import Limits

current_runner = ContextVar("current_runner", default=None)
log = logging.getLogger("support_agent.workflow")


def present(state):
    rows = state["results"]
    agents = [r["agent"] for r in rows]
    trace = [
        dict(
            agent=r["agent"],
            tool=r["task"]["tool"],
            args={"order_id": r["task"]["order_id"]},
            result=r["data"],
        )
        for r in rows
    ]
    return dict(
        approval_id=state.get("approval_id"),
        approval_status=state.get("approval_status"),
        receipt=state.get("receipt"),
        agent=agents[0] if len(set(agents)) == 1 else "supervisor",
        reply=state["reply"],
        trace=trace,
        usage=state.get("usage", {}),
        model=state["model"],
        events=state["events"],
        status=state["status"],
        intents=state["intents"],
        retries=state["retries"],
        ticket_id=state.get("ticket_id"),
        latency_ms=state["latency_ms"],
        remaining=state["remaining"],
        pending=[{"detail": state["loose_detail"]}]
        if state.get("loose_detail")
        else [state["refund_draft"]]
        if state.get("refund_draft")
        else [
            t
            for t in state["plan"]
            if not t["order_id"] and t["tool"] not in {"policy", "history", "escalate"}
        ]
        if state["question"]
        else [],
        handoffs=sum(a != b for a, b in zip(agents, agents[1:])),
        error=state.get("error"),
    )


def _execute(engine, identity, w, *, invoke=None, providers=None, policies=None, force_model=False):
    if isinstance(w, dict):
        return w
    run = storage.Run(engine, identity, w)
    runner = Runner(run, providers or configured(), policies, force_model)
    token = current_runner.set(runner)
    try:
        with tool_scope(engine, identity):
            if invoke:
                initial = run.initial()
                history = [
                    (AIMessage if m["role"] == "assistant" else HumanMessage)(content=m["content"])
                    for m in initial["history"]
                ]
                raw = invoke(initial["message"], history=history)
            else:
                raw = present(runner.execute())
        trace = raw.get("trace", [])
        orders = set()
        payments = set()
        for entry in trace:
            data = entry.get("result")
            if isinstance(data, dict) and data.get("order_id") and not data.get("error"):
                orders.add(data["order_id"])
                if data.get("payment_id"):
                    payments.add(data["payment_id"])
        out = dict(raw, reply=safe_reply(raw["reply"]), trace=public_trace(trace))
        out.setdefault("status", "completed")
        out.setdefault("usage", {})
        saved = run.finish(out, orders, payments, raw.get("pending", []))
        for event in saved.get("events", []):
            log.info(
                "agent_step",
                extra={
                    "extra_fields": dict(
                        workflow_id=w.id,
                        request_id=sha256(w.request_id.encode()).hexdigest()[:24],
                        model=saved["model"],
                        usage=saved["usage"],
                        completion=saved["status"],
                        **{k: v for k, v in event.items() if k not in {"order_id", "evidence"}},
                    )
                },
            )
        return saved
    except Exception as exc:
        run.interrupt("execution_failed")
        log.warning(
            "workflow_interrupted",
            extra={"extra_fields": {"workflow_id": w.id, "category": "execution_failed"}},
        )
        if isinstance(exc, BusinessError):
            raise
        raise OrchestrationError() from exc
    finally:
        current_runner.reset(token)
        runner.close()


def turn(
    engine,
    identity,
    message,
    session_id=None,
    request_id=None,
    *,
    mode=None,
    limits=None,
    reply_to=None,
    **kwargs,
):
    if not message.strip() or len(message) > 4000 or (session_id and len(session_id) > 128):
        raise InvalidRequestError()
    w = storage.begin(
        engine,
        identity,
        session_id,
        safe_text(message),
        request_id or uuid4().hex,
        limits or Limits.configured(),
        mode or os.getenv("RESOLVE_AGENT_MODE", "multi"),
        reply_to=reply_to,
    )
    return _execute(engine, identity, w, **kwargs)


def recover(engine, identity, workflow_id, *, public=False, **kwargs):
    return _execute(
        engine, identity, storage.resume(engine, identity, workflow_id, public=public), **kwargs
    )


def sandbox_refund(engine, identity, command, request_id, *, limits=None):
    """Explicit trusted synthetic transaction for recovery exercises. Never a chat tool."""
    data = command.model_dump(mode="json")
    data["reason"] = safe_text(data["reason"])
    w = storage.begin(
        engine,
        identity,
        None,
        "Synthetic settlement",
        request_id,
        limits or Limits.configured(),
        "multi",
        data,
    )
    return _execute(engine, identity, w)


def request_review(engine, identity, command, key):
    """Compatibility endpoint submits to the same graph and cannot settle."""
    from src.services.commerce import Commerce

    Commerce(engine, identity).payment(command.order_id)
    data = command.model_dump(mode="json")
    data["reason"] = safe_text(data["reason"])
    w = storage.begin(
        engine,
        identity,
        None,
        "Refund requested for order " + str(command.order_id),
        "intake." + sha256(key.encode()).hexdigest(),
        Limits.configured(),
        os.getenv("RESOLVE_AGENT_MODE", "multi"),
        intake=data,
    )
    return _execute(engine, identity, w)
