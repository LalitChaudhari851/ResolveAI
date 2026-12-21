"""Bounded, provider-free comparison of identical read plans on fresh synthetic stores."""

import argparse
import json
import logging
import os
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch

from sqlalchemy import event, select
from sqlalchemy.orm import Session

from eval.experiment import FaultPolicy, catalog, fixtures
from eval.live import ROOT, atomic
from eval.metrics import pct
from src.core.exceptions import OrchestrationError
from src.database.engine import get_engine
from src.database.models import Workflow
from src.services.security import customer_identity
from src.workflows import graph, runtime
from src.workflows.types import Limits, Plan, Task

PLANS = {
    "single_read": [Task(tool="status", order_id=1001)],
    "independent": [
        Task(tool="details", order_id=1001),
        Task(tool="payment", order_id=1002),
        Task(tool="eligibility", order_id=1006),
    ],
    "dependent": [
        Task(tool="payment", order_id=1001),
        Task(tool="eligibility", order_id=1001, after=[0]),
    ],
    "fault": [Task(tool="status", order_id=1001), Task(tool="policy", topic="shipping")],
    "recovery": [Task(tool="status", order_id=1001), Task(tool="payment", order_id=1003)],
}


def run_once(folder, case, kind, mode):
    plan = Plan(tasks=PLANS[kind])
    digest = sha256(plan.model_dump_json().encode()).hexdigest()
    db = get_engine("sqlite:///" + (folder / "trial.db").resolve().as_posix())
    lock_errors = []

    @event.listens_for(db, "handle_error")
    def on_error(error):
        if getattr(error.original_exception, "sqlite_errorcode", 0) in (5, 6):
            lock_errors.append(1)

    windows = []
    interruptions = []
    worker = graph.Runner.worker
    join = graph.Runner.join

    def measured(self, job):
        start = perf_counter()
        try:
            return worker(self, job)
        finally:
            windows.append((start, perf_counter(), job["wave"]))

    def interrupt_once(self, state):
        if kind == "recovery" and not interruptions:
            interruptions.append(1)
            raise RuntimeError("Synthetic join interruption")
        return join(self, state)

    try:
        principal = customer_identity(fixtures(db, case)["customer"])
        with (
            patch.object(graph, "supervise", return_value=(plan, {}, {}, None)) as planner,
            patch.object(graph.Runner, "worker", measured),
            patch.object(graph.Runner, "join", interrupt_once),
        ):
            start = perf_counter()
            try:
                result = runtime.turn(
                    db,
                    principal,
                    "Synthetic read comparison",
                    mode=mode,
                    policies=FaultPolicy("tool_timeout" if kind == "fault" else None),
                    limits=Limits(retries=0, seconds=300),
                )
            except OrchestrationError:
                if not interruptions:
                    raise
                with Session(db) as session:
                    wid = session.scalar(
                        select(Workflow.id).where(Workflow.status == "interrupted")
                    )
                result = runtime.recover(db, principal, wid)
            elapsed = 1000 * (perf_counter() - start)
            calls = planner.call_count
        steps = [s for s in result["events"] if s["tool"] != "open_ticket"]
        duration = sum(
            max(e for _, e, w in windows if w == wave) - min(t for t, _, w in windows if w == wave)
            for wave in {w for _, _, w in windows}
        )
        expected = ["ok"] * len(plan.tasks)
        if kind == "fault":
            expected[-1] = "failed"
        ok = (
            calls == 1
            and len(windows) == len(plan.tasks)
            and [s["status"] for s in steps] == expected
            and [(s["tool"], s["order_id"], s["after"]) for s in steps]
            == [(t.tool, t.order_id, t.after) for t in plan.tasks]
            and bool(result["ticket_id"]) == (kind == "fault")
            and result["status"] == ("partial" if kind == "fault" else "completed")
            and bool(interruptions) == (kind == "recovery")
        )
        return dict(
            kind=kind,
            mode=mode,
            digest=digest,
            correct=ok,
            wall_ms=round(elapsed, 3),
            worker_ms=round(1000 * duration, 3),
            sum_ms=round(1000 * sum(e - s for s, e, _ in windows), 3),
            invocations=len(windows),
            waves=len({w for _, _, w in windows}),
            lock_errors=len(lock_errors),
            ticket=bool(result["ticket_id"]),
            recovered=bool(interruptions),
            routing_calls=calls,
            evidence=[s["evidence"] for s in steps],
        )
    finally:
        db.dispose()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--repeat", type=int, default=3)
    args = p.parse_args()
    if (
        not args.output.resolve().is_relative_to((ROOT / ".local").resolve())
        or not 1 <= args.repeat <= 20
        or args.output.exists()
    ):
        p.error("Use a new file in .local and 1 to 20 repeats")
    os.environ.update(
        RESOLVE_ENV="evaluation",
        RESOLVE_PROVIDER="offline",
        RESOLVE_FALLBACK="",
        RESOLVE_OFFLINE_FIXTURES="0",
        LANGSMITH_TRACING="false",
        LANGCHAIN_TRACING_V2="false",
    )
    logging.disable(logging.WARNING)
    fixture = next(c for c in catalog() if c.split == "dev" and c.fixture == "standard")
    args.output.parent.mkdir(exist_ok=True, parents=True)
    rows = []
    for repeat in range(args.repeat):
        for index, kind in enumerate(PLANS):
            for mode in ["single", "multi"] if (index + repeat) % 2 == 0 else ["multi", "single"]:
                with TemporaryDirectory(dir=args.output.parent) as folder:
                    rows.append(run_once(Path(folder), fixture, kind, mode))
            if any(rows[-1][k] != rows[-2][k] for k in ("digest", "evidence")):
                rows[-1]["correct"] = rows[-2]["correct"] = False
    stats = []
    for kind in PLANS:
        for mode in ("single", "multi"):
            group = [r for r in rows if r["mode"] == mode and r["kind"] == kind]
            stats.append(
                dict(
                    kind=kind,
                    mode=mode,
                    passed=sum(r["correct"] for r in group),
                    **{
                        k: pct([r[k] for r in group], 0.5)
                        for k in ("wall_ms", "worker_ms", "sum_ms", "invocations", "waves")
                    },
                )
            )
    atomic(args.output, json.dumps(dict(rows=rows, summary=stats), indent=2))
    print(len(rows), "runs,", sum(r["correct"] for r in rows), "passed")
    raise SystemExit(int(not all(r["correct"] for r in rows)))


if __name__ == "__main__":
    main()
