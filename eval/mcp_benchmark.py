"""Matched customer reads through the shared dispatcher and genuine MCP stdio."""

import argparse
import json
import tracemalloc
from time import perf_counter
from uuid import uuid4

from eval.phase6 import isolated, offline, save, times


def cases(ticket):
    from src.protocol.registry import REGISTRY, OrderArg, validate

    plans = []
    for name, spec in REGISTRY.items():
        args = (
            {"order_id": 1001}
            if spec.args == OrderArg
            else {
                "search_policy": {"topic": "return policy"},
                "get_authorized_source_metadata": {"source": "return-t0-v2.md"},
                "retrieve_policy_evidence": {"source": "return-t0-v2.md"},
                "get_ticket_status": {"ticket_id": ticket},
            }.get(name, {})
        )
        plans.append((name, validate(name, args).model_dump(), "ok"))
    for name, args in [
        ("get_payment_status", {"order_id": 1011}),
        ("get_order_details", {"order_id": 1013}),
        ("search_policy", {"topic": "manager approval policy"}),
        ("get_authorized_source_metadata", {"source": "shipping-t2-v2.md"}),
    ]:
        plans.append((name, validate(name, args).model_dump(), "denied"))
    return plans


def correct(name, status, data, expected, ticket):
    if status != expected:
        return False
    if expected == "denied":
        return not data
    if name == "get_ticket_status":
        return data["status"] == "open" and data["ticket_id"] == ticket
    if name == "get_authorized_ticket_history":
        return [ticket, "open"] in data["tickets"]
    if name == "get_order_history":
        return [1001, "delivered"] in data["orders"]
    if name == "check_knowledge_health":
        return data["healthy"]
    if name == "get_authorized_source_metadata":
        return data["metadata"]["id"] == "return-t0-v2"
    if name in ("search_policy", "retrieve_policy_evidence"):
        return "30 days" in data["text"] and "return-t0-v2" in data["text"]
    if data["order_id"] != 1001:
        return False
    if name == "prepare_escalation":
        return "delivered" in data["text"] and "No ticket created" in data["text"]
    if name == "check_cancellation_eligibility":
        return data["cancellable"] is False and data["status"] == "delivered"
    if name == "get_order_details":
        return data["amount"] == "79.99" and "Wireless Headphones" in data["items"]
    if name in ("check_return", "check_refund_eligibility"):
        return (
            data["eligible"]
            and data["available"] == "79.99"
            and (name != "check_return" or "30 days" in data["policy"])
        )
    if name in ("get_payment_history", "get_refund_status"):
        return data["claims"] == [] and data["reviews"] == []
    if name in ("get_payment_status", "inspect_payment_discrepancy"):
        return data["payment"] == "paid" and data["amount"] == "79.99"
    return data["status"] == "delivered"


def run(db, owner, repeats):
    from sqlalchemy.orm import Session

    from src.core.exceptions import ResourceNotFoundError
    from src.database.models import SupportTicket
    from src.protocol.client import Bridge
    from src.protocol.registry import execute

    with Session(db) as s, s.begin():
        row = SupportTicket(
            **owner.model_dump(), order_id=1001, subject="Synthetic return", status="open"
        )
        s.add(row)
        s.flush()
        ticket = row.ticket_id
    plans = cases(ticket)
    rows = []

    def invoke(mode, name, args):
        corr = uuid4().hex
        started = perf_counter()
        try:
            if mode == "mcp":
                reply, _ = pipe.call(owner, name, args, corr)
            else:
                reply = execute(db, owner, name, args, corr)
            elapsed = (perf_counter() - started) * 1000
            return elapsed, [reply.status, reply.data.model_dump(exclude_none=True), reply.evidence]
        except ResourceNotFoundError:
            if mode != "direct":
                raise
            return (perf_counter() - started) * 1000, ["denied", {}, []]

    with Bridge(db) as pipe:
        cold = pipe.initialized_ms
        for mode in ("direct", "mcp"):
            invoke(mode, *plans[0][:2])
        for i in range(repeats):
            for name, args, expected in plans:
                row = {"tool": name, "expected": expected}
                modes = ("direct", "mcp") if i % 2 == 0 else ("mcp", "direct")
                values = {}
                for mode in modes:
                    ms, value = invoke(mode, name, args)
                    values[mode] = value
                    row[mode + "_ms"] = round(ms, 4)
                    row[mode + "_correct"] = correct(name, *value[:2], expected, ticket)
                    row[mode + "_ok"] = value[0] == "ok"
                row["equal"] = values["direct"] == values["mcp"]
                row["authorization_match"] = values["direct"][0] == values["mcp"][0]
                start = perf_counter()
                blob = json.dumps([name, args, values["direct"]], separators=(",", ":")).encode()
                json.loads(blob)
                row.update(json_ms=round((perf_counter() - start) * 1000, 5), bytes=len(blob))
                rows.append(row)
        memory = {}
        for mode in ("direct", "mcp"):
            tracemalloc.start()
            try:
                for name, args, _ in plans:
                    invoke(mode, name, args)
                memory[mode] = tracemalloc.get_traced_memory()[1]
            finally:
                tracemalloc.stop()
        assert not pipe.start()

    def count(k):
        return sum(int(r[k]) for r in rows)

    m = dict(
        repeats=repeats,
        paired=len(rows),
        positive=sum(r["expected"] == "ok" for r in rows),
        cold_ms=cold,
        avoided_initializations=len(rows) - 1,
        peak_parent_python_bytes=memory,
        **{
            k: count(k)
            for k in (
                "direct_ok",
                "mcp_ok",
                "direct_correct",
                "mcp_correct",
                "equal",
                "authorization_match",
            )
        },
        **{k: times(r[k] for r in rows) for k in ("direct_ms", "mcp_ms", "json_ms", "bytes")},
    )
    return m, rows


def hybrid_checks(db, owner):
    """Additional end-to-end checks excluded from timed read pairs."""
    from unittest.mock import patch

    from src.protocol.client import close_all
    from src.workflows.inference import Inference, Settings
    from src.workflows.runtime import turn

    checks = []
    prompts = [
        ("Track 1002 and check payment on 1003", "completed", ["shipped", "pending"]),
        ("What is your return policy?", "completed", ["return-t0-v2"]),
        ("Can I return order 1001?", "completed", ["79.99 USD", "return-t0-v2"]),
        ("Show manager approval policy", "blocked", ["unavailable"]),
        ("Refund order 1001?", "clarify", []),
    ]
    try:
        for mode in ("single", "multi"):
            for text, expected, facts in prompts:
                outputs = []
                for backend in ("direct", "mcp"):
                    with patch.dict("os.environ", RESOLVE_TOOL_TRANSPORT=backend):
                        provider = Inference(
                            Settings(
                                provider="offline", model="offline", version="v3", routing="hybrid"
                            )
                        )
                        r = turn(db, owner, text, mode=mode, providers=[provider])
                        if provider.calls or any(
                            e.get("execution", {}).get("backend") != backend for e in r["events"]
                        ):
                            raise ValueError("Unexpected provider or transport")
                        outputs.append((r["status"], r["reply"], r["model"]["route"], r["intents"]))
                status, reply, route, tools = outputs[0]
                checks.append(
                    dict(
                        mode=mode,
                        route=route,
                        tools=tools,
                        equal=outputs[0] == outputs[1],
                        expected=status == expected and all(f in reply for f in facts),
                    )
                )
    finally:
        close_all()
    return checks


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--repeats", type=int, choices=range(1, 21), default=4)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    offline()
    from src.services.security import customer_identity

    with isolated() as (db, actors):
        metrics, rows = run(db, customer_identity(actors["customer"]), args.repeats)
        metrics["hybrid_checks"] = hybrid_checks(db, customer_identity(actors["customer"]))
    save(args.output, metrics, rows)
    if not all(x["equal"] and x["expected"] for x in metrics["hybrid_checks"]):
        raise SystemExit("Hybrid outcome mismatch")
    if min(
        metrics[k] for k in ("direct_correct", "mcp_correct", "equal", "authorization_match")
    ) != len(rows):
        raise SystemExit("Outcome mismatch")


if __name__ == "__main__":
    main()
