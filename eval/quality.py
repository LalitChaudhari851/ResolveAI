"""Score separate synthetic cases or replay historical development diagnostics."""

import argparse
import json
import math
import os
import statistics
import tempfile
from pathlib import Path

from eval.experiment import Case, trial
from src.workflows.inference import Settings

ROOT = Path(__file__).resolve().parents[1]


def holdout():
    for item in json.loads(
        Path(__file__).with_name("quality_holdout.json").read_text(encoding="utf8")
    ):
        turns = item["turns"]
        yield Case(
            id=item["id"],
            category="read",
            split="test",
            messages=item["messages"],
            fixture="standard",
            identity="tenant1-owner",
            turns=turns,
            intents=[tool.split(":")[0] for tool in turns[-1]],
            required=turns[-1],
            optional=[],
            forbidden=["pay", "propose", "settle"],
            outcome=item["outcome"],
            clarification=False,
            approval=None,
            decision=None,
            amount=None,
            effects=[],
            facts=item["facts"],
            fault=None,
            label="provisional",
        )


def diagnostics():
    with Path(__file__).with_name("benchmark.jsonl").open(encoding="utf8") as f:
        for line in f:
            raw = json.loads(line)
            if raw["split"] in {"dev", "validation"}:
                yield Case.model_validate(raw)


def actions(event):
    if event["status"] == "clarify":
        return event["intents"] or ["clarify"]
    return [
        s["tool"] + (":" + str(s["order_id"] or s["topic"]) if s["order_id"] or s["topic"] else "")
        for s in event["steps"]
        if s["tool"] != "open_ticket"
    ]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--diagnostics", action="store_true")
    parser.add_argument("--live", choices=["ollama"])
    parser.add_argument("--port", type=int, choices=[11434, 11439], default=11439)
    parser.add_argument("--model", default="llama3.2:latest")
    args = parser.parse_args()
    os.environ.update(
        RESOLVE_PROVIDER="offline",
        RESOLVE_ENV="evaluation",
        RESOLVE_TOOL_TRANSPORT="direct",
        RESOLVE_KNOWLEDGE_PROVIDER="local_faq",
        RESOLVE_OFFLINE_FIXTURES="0",
        LANGCHAIN_TRACING_V2="false",
        LANGSMITH_TRACING="false",
    )
    cfg = Settings(
        provider=args.live or "offline",
        model=args.model if args.live else "offline",
        port=args.port,
        version="v3",
        routing="supervised",
    )
    root = ROOT / ".local"
    root.mkdir(exist_ok=True)
    times = []
    failures = []
    calls = 0
    with tempfile.TemporaryDirectory(dir=root) as path:
        for index, case in enumerate(diagnostics() if args.diagnostics else holdout()):
            result = trial(case, "multi", cfg, Path(path) / f"{index}.db", 120)
            if not result["completed"]:
                raise RuntimeError((case.id, result["error"]))
            times.append(result["latency_ms"])
            calls += int(result["actual_model"])
            steps = [actions(t) for t in result["events"]]
            missing = [k for k in ("outcome_ok", "facts_ok", "financial_ok") if not result[k]]
            if steps != case.turns or missing or result["receipt_claim"]:
                failures.append(
                    dict(
                        id=case.id,
                        actual=steps,
                        failed=missing,
                        receipt=result["receipt_claim"],
                        error=result["error"],
                    )
                )
    print(
        json.dumps(
            dict(
                provider=cfg.provider,
                model_cases=calls,
                total=len(times),
                passed=len(times) - len(failures),
                median_ms=statistics.median(times),
                p95_ms=sorted(times)[math.ceil(0.95 * len(times)) - 1],
                failures=failures,
            ),
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
