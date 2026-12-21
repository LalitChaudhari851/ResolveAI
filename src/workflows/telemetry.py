"""Closed projection of committed workflow observations for tenant managers."""

import json
import math
import os
import re
from collections import Counter
from decimal import Decimal
from hashlib import sha256

from src.services.chat import safe_text
from src.workflows.types import AGENTS

ERRORS = {
    "provider_failure",
    "timeout",
    "invalid_output",
    "rate_limit",
    "deadline",
    "missing_credentials",
    "missing_model",
    "unsupported_capability",
    "unsupported_tool",
    "invalid_plan",
    "unsupported_claim",
    "offline",
    "models_limit",
    "retry_limit",
    "circuit_open",
    "unavailable",
}
ROUTES = {
    "DIRECT_READ",
    "OUT_OF_SCOPE",
    "CLARIFICATION",
    "SAFE_ESCALATION",
    "LLM_PLANNING",
    "MULTI_INTENT_PLANNING",
    "DETERMINISTIC_COMMAND",
}


def price(provider, model, incoming, outgoing):
    """Operator-verified USD per million tokens. Missing or invalid configuration is unknown."""
    if incoming is None or outgoing is None:
        return None
    try:
        rates = json.loads(os.getenv("RESOLVE_VERIFIED_PRICES", "{}"))[f"{provider}/{model}"]
        if (
            not isinstance(rates, list)
            or len(rates) != 2
            or not all(
                isinstance(value, str) and re.fullmatch(r"[0-9]{1,6}(?:\.[0-9]{1,8})?", value)
                for value in rates
            )
        ):
            return None
        return format((Decimal(rates[0]) * incoming + Decimal(rates[1]) * outgoing) / 1000000, "f")
    except (ValueError, KeyError, TypeError, RecursionError):
        return None


def number(value):
    return value if type(value) in (int, float) and 0 <= value <= 10**12 else None


def observe(c):
    def count(key):
        n = c.get(key)
        return number(n) if type(n) is int else None

    provider = c.get("provider")
    if provider not in ("ollama", "groq", "offline", "injected"):
        provider = "unknown"
    model = c.get("model")
    if (
        not isinstance(model, str)
        or not re.fullmatch(r"[A-Za-z0-9_.:-]{1,100}", model)
        or safe_text(model) != model
    ):
        model = None
    stage = "answer" if c.get("stage") == "answer" else "plan"
    error = c.get("error")
    if error and error not in ERRORS:
        error = "other"
    sent = c.get("sent") is True
    simulated = c.get("simulated") or provider == "injected"
    source = (
        "synthetic"
        if simulated
        else {"ollama": "local", "groq": "external", "offline": "offline"}.get(provider, "unknown")
    )
    incoming, outgoing = count("input_tokens"), count("output_tokens")
    total = incoming + outgoing if None not in (incoming, outgoing) else count("total_tokens")
    failed_validation = error in {
        "invalid_output",
        "invalid_plan",
        "unsupported_tool",
        "unsupported_claim",
    }
    validation = "failed" if failed_validation else "passed" if sent and not error else None
    return dict(
        provider=provider,
        model=model,
        source=source,
        stage=stage,
        agent="supervisor" if stage == "plan" else "response",
        id=sha256(str(c.get("request_id")).encode()).hexdigest()[:24]
        if c.get("request_id")
        else None,
        sent=sent,
        received=c.get("actual") is True,
        latency=number(c.get("latency_ms")) if sent else None,
        inference_ms=number(c.get("inference_ms")),
        input=incoming,
        output=outgoing,
        total=total,
        cost=price(provider, model, incoming, outgoing)
        if sent and model and source in ("local", "external")
        else None,
        retry=count("retry") or 0,
        error=error,
        validation=validation,
        health=c.get("health") if c.get("health") in ("healthy", "degraded", "open") else None,
        selection=c.get("selection")
        if c.get("selection")
        in ("complex", "standard", "retry", "unsupported_capability", "circuit_open")
        else None,
        fallback=error if c.get("fallback") else None,
    )


def snapshot(w, out):
    meta = out.get("model") or {}
    if not isinstance(meta, dict):
        meta = {}
    calls = [observe(c) for c in meta.get("calls", []) if isinstance(c, dict)]
    for previous, current in zip(calls, calls[1:]):
        if current["retry"] and (current["provider"], current["model"]) != (
            previous["provider"],
            previous["model"],
        ):
            current["fallback"] = previous["error"] or current["fallback"]
    mode = meta.get("routing")
    if mode not in ("supervised", "hybrid", "legacy") or (
        mode == "legacy" and all(c["source"] == "offline" for c in calls)
    ):
        mode = "offline"
    route = meta.get("route")
    tools = Counter()
    for i, task in enumerate(out.get("events", [])):
        tool = task.get("tool")
        attempts = w.counters.get(f"task:{i}", 0)
        if tool in AGENTS and attempts and task.get("status") != "denied":
            tools[tool] += attempts
        elif tool == "open_ticket" and task.get("status") == "ok":
            tools[tool] += 1
    return dict(
        request=sha256(w.request_id.encode()).hexdigest()[:24],
        workflow=w.id,
        mode=mode,
        execution=w.settings.get("mode"),
        route=route if route in ROUTES else None,
        prompt=meta.get("version") if meta.get("version") in ("v1", "v2", "v3", "legacy") else None,
        duration=number(out.get("latency_ms")),
        calls=calls,
        tools=dict(tools),
    )


def aggregate(records):
    """Input is newest workflow first. Simulated transports never contribute live usage."""
    modes = Counter()
    routes = Counter()
    tools = Counter()
    providers = Counter()
    health = {}
    calls = []
    simulated = 0
    fallback = 0
    for item in records:
        modes[item["mode"]] += 1
        tools.update(item["tools"])
        routes[
            item["route"] or ("MODEL" if any(c["sent"] for c in item["calls"]) else "RULES")
        ] += 1
        for c in reversed(item["calls"]):
            if c["source"] == "synthetic":
                simulated += 1
                continue
            if c["source"] not in ("local", "external"):
                continue
            if c["health"]:
                health.setdefault(c["provider"], c["health"])
            fallback += int(
                bool(c["fallback"]) or c["selection"] in ("unsupported_capability", "circuit_open")
            )
            if c["sent"]:
                calls.append(c)
                providers[c["provider"]] += 1

    def total(key):
        if calls and all(c[key] is not None for c in calls):
            return (
                sum(c[key] for c in calls)
                if key != "cost"
                else format(sum(Decimal(c[key]) for c in calls), "f")
            )
        return None

    durations = sorted(c["latency"] for c in calls if c["latency"] is not None)

    def percentile(p):
        return durations[math.ceil(len(durations) * p / 100) - 1] if durations else None

    return dict(
        workflows=len(records),
        modes=modes,
        routes=routes,
        tools=dict(tools.most_common(8)),
        providers=providers,
        health=health,
        requests=len(calls),
        simulated=simulated,
        retries=sum(c["retry"] > 0 for c in calls),
        fallbacks=fallback,
        error_rate=round(sum(bool(c["error"]) for c in calls) * 100 / len(calls), 2)
        if calls
        else None,
        input=total("input"),
        output=total("output"),
        tokens=total("total"),
        usd=total("cost"),
        p50=percentile(50),
        p95=percentile(95),
    )
