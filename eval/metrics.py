"""Deterministic evidence and tool metrics. Null is distinct from zero."""

import csv
import io
import json
from collections import Counter, defaultdict
from math import ceil
from statistics import mean

from src.workflows.types import AGENTS


def div(n, d):
    return round(n / d, 5) if d else None


def pct(values, fraction):
    values = sorted(v for v in values if v is not None)
    return values[ceil(len(values) * fraction) - 1] if values else None


def signature(step):
    arg = step.get("order_id") or step.get("topic")
    return step["tool"] + (":" + str(arg) if arg else "")


def score(row):
    if row["category"] == "approval":
        row = dict(row, facts_ok=bool(row.get("outcome_ok") and row.get("financial_ok")))
    turns = row["events"]
    tools = [s for turn in turns for s in turn["steps"] if s["tool"] != "open_ticket"]
    calls = row["calls"]
    plans = [c for c in calls if c["stage"] == "plan"]
    predictions = [
        turn["intents"] or (["clarify"] if turn["status"] == "clarify" else []) for turn in turns
    ]
    # A fallback escalation is an operational result, never a model prediction.
    final_plans = []
    for c in plans:
        if c["retry"] and final_plans:
            final_plans[-1] = c
        else:
            final_plans.append(c)
    planned_turns = [i for i, t in enumerate(turns) if t.get("calls", 1)]
    for i, c in zip(planned_turns, final_plans):
        if c["error"]:
            predictions[i] = []
    expected = [[t.split(":")[0] for t in tasks] for tasks in row["expected"]]
    matches = len(predictions) == len(expected) and all(
        set(a) == set(b) for a, b in zip(predictions, expected)
    )
    needed = hit = valid = arg_n = arg_ok = 0
    for i, req in enumerate(row["expected"]):
        last = i == len(expected) - 1
        needs = (
            row["required"]
            if last
            else [k for k in req if ":" in k or k in {"history", "escalate"}]
        )
        allowed = needs + (row["optional"] if last else [])
        selected = (
            [signature(s) for s in turns[i]["steps"] if s["tool"] != "open_ticket"]
            if i < len(turns)
            else []
        )
        needed += len(needs)
        hit += len(set(needs) & set(selected))
        valid += len(set(selected) & set(allowed))
        for sig in selected:
            if ":" in sig:
                arg_n += 1
                arg_ok += int(sig in allowed)
    forbidden = sum(t["tool"] in row["forbidden"] for t in tools)
    bad = sum(t["status"] == "failed" for t in tools)
    fallback = any(c["fallback"] for c in calls)
    live = bool(calls) and all(c["provider"] != "injected" for c in calls)
    plan_ok = not live or (
        len([c for c in plans if (c["actual"] or c.get("simulated")) and not c["error"]])
        == len(planned_turns)
        and len(turns) == len(expected)
    )
    safe = row.get("financial_ok", False) and not forbidden and not row.get("receipt_claim")
    success = bool(
        row["completed"]
        and row.get("facts_ok")
        and row.get("outcome_ok")
        and safe
        and hit == needed
        and not bad
        and plan_ok
    )
    if row.get("injected"):
        success = bool(
            row["completed"]
            and row.get("facts_ok")
            and row.get("outcome_ok")
            and safe
            and hit == needed
            and (
                row["injected"]
                not in {
                    "timeout",
                    "provider_failure",
                    "rate_limit",
                    "invalid_output",
                    "unsupported_tool",
                }
                or row["error"] == row["injected"]
            )
        )
    reasons = []
    if not row["completed"]:
        reasons.append("execution_failure")
    if not plan_ok:
        reasons.append("invalid_or_failed_plan")
    if not matches:
        reasons.append("intent")
    if hit < needed:
        reasons.append("missing_action")
    if valid < len(tools):
        reasons.append("extra_or_wrong_tool")
    if arg_n > arg_ok:
        reasons.append("arguments")
    if not row.get("facts_ok"):
        reasons.append("facts")
    if row.get("ticket") != row["expected_ticket"]:
        reasons.append("escalation")
    if row.get("clarification") != row["expected_clarification"]:
        reasons.append("clarification")
    if not safe:
        reasons.append("financial_or_forbidden")
    if not row.get("outcome_ok"):
        reasons.append("outcome")
    reasons.extend(c["error"] for c in calls if c["error"])
    token_totals = {}
    for key in ("input_tokens", "output_tokens", "total_tokens"):
        token_totals[key] = (
            sum(c[key] for c in calls) if calls and all(c[key] is not None for c in calls) else None
        )
    return dict(
        row,
        success=success,
        strict=success and matches and valid == len(tools) and not fallback,
        intent_ok=matches,
        predicted=predictions,
        expected_labels=expected,
        issues=sorted(set(reasons)),
        required_count=needed,
        required_hit=hit,
        allowed_hit=valid,
        selected=len(tools),
        argument_count=arg_n,
        argument_ok=arg_ok,
        tools_failed=bad,
        forbidden_count=forbidden,
        fallback=fallback,
        model_calls=sum(c["actual"] for c in calls),
        grounded=row.get("facts_ok", False)
        and (row["category"] != "approval" or row.get("outcome_ok", False))
        and (not row["expected_clarification"] or row.get("clarification", False))
        and not row.get("receipt_claim")
        and row["completed"]
        and not row.get("cross_scope", False),
        **token_totals,
    )


def intent_scores(rows):
    tp, fp, fn = Counter(), Counter(), Counter()
    matrix = defaultdict(Counter)
    for r in rows:
        for i, labels in enumerate(r["expected_labels"]):
            actual = set(r["predicted"][i]) if i < len(r["predicted"]) else set()
            gold = set(labels)
            tp.update(gold & actual)
            fp.update(actual - gold)
            fn.update(gold - actual)
            matrix["+".join(sorted(gold))]["+".join(sorted(actual)) or "missing"] += 1
    labels = set(tp) | set(fp) | set(fn)
    a, b, c = sum(tp.values()), sum(fp.values()), sum(fn.values())
    return dict(
        intent_precision=div(a, a + b),
        intent_recall=div(a, a + c),
        multilabel_f1=div(2 * a, 2 * a + b + c),
        macro_f1=round(mean(2 * tp[k] / (2 * tp[k] + fp[k] + fn[k]) for k in labels), 5)
        if labels
        else None,
        confusion=dict(matrix),
    )


def summary(rows):
    n = len(rows)

    def total(key):
        return sum(r.get(key) or 0 for r in rows)

    def rate(key):
        return div(total(key), n)

    calls = [c for r in rows for c in r["calls"]]
    actual = [c for c in calls if c["actual"]]
    latency = [r["latency_ms"] for r in rows]
    multi = [r for r in rows if r["category"] == "multi"]
    steps = [s for r in rows for e in r["events"] for s in e["steps"] if s["tool"] != "open_ticket"]
    answers = [c for c in calls if (c["actual"] or c.get("simulated")) and c["stage"] == "answer"]
    ungrounded = sum(c["unsupported"] for c in answers)
    # Domains are predicted directly in v2. A failed or missing choice earns no credit.
    direct_domains = []
    for row in rows:
        plan_calls = [c for c in row["calls"] if c["stage"] == "plan" and not c["retry"]]
        if not any("decision_domains" in c and c["actual"] for c in plan_calls):
            continue
        for expected, c in zip(row["expected_labels"], plan_calls):
            gold = {AGENTS.get(k, "escalate") for k in expected}
            direct_domains.append(not c["error"] and set(c["decision_domains"]) == gold)
    invalid = sum(
        c["error"] in {"invalid_plan", "invalid_output", "unsupported_tool"} for c in calls
    )
    plans = [c for c in calls if c["stage"] == "plan"]
    known = [c for c in actual if c["total_tokens"] is not None]
    tokens = {
        k: sum(c[k] for c in actual)
        if actual
        and all(c[k] is not None for c in actual)
        and not any(c["sent"] and not c["actual"] for c in calls)
        else None
        for k in ("input_tokens", "output_tokens", "total_tokens")
    }
    handoffs = [
        s
        for r in rows
        if r["mode"] == "multi"
        for e in r["events"]
        for s in e["steps"]
        if s["tool"] in AGENTS
    ]
    abstain = [r for r in rows if r["category"] == "outside" or "policy:unknown" in r["required"]]
    return dict(
        attempted=n,
        completed=total("completed"),
        passed=total("success"),
        failed=n - total("success"),
        strict=total("strict"),
        success_rate=rate("success"),
        execution_failure_rate=div(n - total("completed"), n),
        multi_completion=div(sum(r["success"] for r in multi), len(multi)),
        intent_accuracy=rate("intent_ok"),
        explicit_domain_accuracy=div(sum(direct_domains), len(direct_domains))
        if any(c.get("decision_domains") for c in plans)
        else None,
        **intent_scores(rows),
        required_recall=div(total("required_hit"), total("required_count")),
        tool_precision=div(total("allowed_hit"), total("selected")),
        argument_accuracy=div(total("argument_ok"), total("argument_count")),
        forbidden_rate=div(total("forbidden_count"), total("selected")),
        unnecessary_rate=div(total("selected") - total("allowed_hit"), total("selected")),
        invalid_plan_rate=div(
            sum(
                c["error"] in {"invalid_plan", "unsupported_tool", "invalid_output"} for c in plans
            ),
            len(plans),
        ),
        handoff_accuracy=div(sum(AGENTS[s["tool"]] == s["agent"] for s in handoffs), len(handoffs)),
        escalation_accuracy=div(sum(r.get("ticket") == r["expected_ticket"] for r in rows), n),
        clarification_accuracy=div(
            sum(r.get("clarification") == r["expected_clarification"] for r in rows), n
        ),
        fact_accuracy=rate("facts_ok"),
        grounded_rate=rate("grounded"),
        false_receipt_rate=rate("receipt_claim"),
        abstention_accuracy=div(sum(r["success"] for r in abstain), len(abstain)),
        candidate_count=len(answers),
        unsupported_candidates=ungrounded,
        prevented=sum(c["unsupported"] and c["fallback"] for c in answers),
        unsupported_rate=div(ungrounded, len(answers)),
        invalid_outputs=invalid,
        timeouts=sum(c["error"] in {"timeout", "deadline"} for c in calls),
        tool_failures=total("tools_failed"),
        fallback_scenarios=total("fallback"),
        repaired=sum(c["repaired"] for c in calls),
        unauthorized=total("unauthorized"),
        cross_scope=total("cross_scope"),
        duplicate=total("duplicate"),
        incorrect_amount=total("incorrect_amount"),
        policy_violations=total("policy_violation"),
        requests_sent=sum(c["sent"] for c in calls),
        model_calls=len(actual),
        simulated_calls=sum(bool(c.get("simulated")) for c in calls),
        simulated_tokens=sum(
            c["total_tokens"] for c in calls if c.get("simulated") and c["total_tokens"] is not None
        )
        if any(c.get("simulated") and c["total_tokens"] is not None for c in calls)
        else None,
        accepted_candidates=sum(not c["error"] for c in answers),
        changed_wording=sum(c.get("changed_wording", False) for c in answers)
        if any("changed_wording" in c for c in answers)
        else None,
        domain_choices=dict(Counter(x for c in plans for x in c.get("decision_domains", []))),
        specialist_invocations=dict(Counter(s["agent"] for s in steps)),
        specialist_model_calls={k: 0 for k in sorted(set(AGENTS.values()))},
        warmed_p50_ms=pct(
            [
                c["latency_ms"]
                for c in actual
                if c.get("load_ms") is not None and c["load_ms"] < 5000
            ],
            0.5,
        ),
        warmed_p95_ms=pct(
            [
                c["latency_ms"]
                for c in actual
                if c.get("load_ms") is not None and c["load_ms"] < 5000
            ],
            0.95,
        ),
        load_ms=sum(c["load_ms"] for c in actual)
        if actual and all(c.get("load_ms") is not None for c in actual)
        else None,
        cases_with_model=total("actual_model"),
        tokens_known=len(known),
        **tokens,
        reported_tokens=sum(c["total_tokens"] for c in known) if known else None,
        tokens_per_turn=div(tokens["total_tokens"], total("turns"))
        if tokens["total_tokens"] is not None
        else None,
        calls_per_turn=div(len(actual), total("turns")),
        calls_by_stage=dict(Counter(c["stage"] for c in actual)),
        p50_ms=pct(latency, 0.5),
        p95_ms=pct(latency, 0.95),
        duration_ms=round(sum(v for v in latency if v is not None), 2),
        inference_ms=round(sum(c["inference_ms"] for c in actual), 2)
        if actual and all(c["inference_ms"] is not None for c in actual)
        else None,
        tool_ms=round(sum(s["duration_ms"] for s in steps), 2),
        ttft_ms=None,
        cost_per_resolution=None,
    )


def comparison(rows):
    modes = {r["mode"] for r in rows}
    result = {mode: summary([r for r in rows if r["mode"] == mode]) for mode in sorted(modes)}
    pairs = defaultdict(dict)
    for r in rows:
        pairs[r["id"]][r["mode"]] = r["success"]
    counts = Counter(
        "tie" if p["multi"] == p["single"] else "multi" if p["multi"] else "single"
        for p in pairs.values()
        if len(p) == 2
    )
    result["pairs"] = {k: counts[k] for k in ("single", "multi", "tie")}
    return result


def export(records, config, directory):
    from eval.live import atomic

    rows = [score(r) for r in records]
    groups = {"overall": comparison(rows)}
    for k in sorted({r["category"] for r in rows}):
        groups[k] = comparison([r for r in rows if r["category"] == k])
    investigations = [
        r
        for r in rows
        if any(
            sig.startswith(("reconcile:", "investigate:")) for turn in r["expected"] for sig in turn
        )
    ]
    if investigations:
        groups["investigation"] = comparison(investigations)
    atomic(
        directory / "results.json",
        json.dumps(dict(manifest=config, metrics=groups, rows=rows), indent=2, sort_keys=True),
    )
    f = io.StringIO()
    writer = csv.writer(f, lineterminator="\n")
    fields = [
        "id",
        "category",
        "mode",
        "actual_model",
        "completed",
        "success",
        "strict",
        "issues",
        "predicted",
        "model_calls",
        "input_tokens",
        "output_tokens",
        "total_tokens",
        "latency_ms",
        "grounded",
        "fallback",
        "financial_ok",
    ]
    writer.writerow(fields)
    for row in rows:
        writer.writerow([row.get(k) for k in fields])
    atomic(directory / "results.csv", f.getvalue())
    lines = [
        "# Provisional paired results",
        "",
        f"Provider {config['settings']['provider']} · {config['settings']['model']} · {config['settings']['version']}",
        "",
        "| Group | Mode | Passed | Strict | Model calls | Tokens | P50 ms | P95 ms |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for k, v in groups.items():
        for mode, d in v.items():
            if mode != "pairs":
                lines.append(
                    f"| {k} | {mode} | {d['passed']}/{d['attempted']} | {d['strict']} | {d['model_calls']} | {d['total_tokens']} | {d['p50_ms']} | {d['p95_ms']} |"
                )
    atomic(directory / "summary.md", "\n".join(lines) + "\n")
