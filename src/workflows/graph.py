"""Each dispatch releases a wave of independent reads or exactly one mutation."""

import logging
import os
from threading import Lock
from time import perf_counter

from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, Send, interrupt
from pydantic import ValidationError

from src.core.exceptions import BusinessError, DatabaseOperationError, ResourceNotFoundError
from src.database.models import now
from src.knowledge.service import Fixture, RetrievalError, provider
from src.protocol.registry import ServiceError, read
from src.services import approvals
from src.services.approval_policy import Actor, ReviewRequired
from src.services.security import check_tool
from src.workflows import specialists
from src.workflows.checkpoint import ScopedSaver
from src.workflows.planner import rules, supervise
from src.workflows.progress import stage
from src.workflows.refund_clarification import STOP, clean, reason_category
from src.workflows.types import WRITES, Plan, RefundDraft, Result, State, Task
from src.workflows.verification import verify

logger = logging.getLogger("support_agent.workflow")


class Runner:
    def __init__(self, run, providers, policies=None, force_model=False):
        self.run = run
        self.providers = providers
        self.policy_lock = Lock()
        self.policies = policies
        self.owns_provider = policies is None
        self.extended = os.getenv("RESOLVE_KNOWLEDGE_PROVIDER", "local_faq") != "local_faq"
        self.force_model = force_model
        self.saver = ScopedSaver(run)

    def policy_reader(self):
        with self.policy_lock:
            if self.policies is None:
                if not self.extended or os.getenv("RESOLVE_TOOL_TRANSPORT") == "mcp":
                    self.policies = specialists.LocalPolicy()
                else:
                    try:
                        self.policies = provider()
                    except RetrievalError as exc:
                        self.policies = Fixture(exc)
            return self.policies

    def close(self):
        if self.owns_provider and hasattr(self.policies, "close"):
            self.policies.close()

    def supervisor(self, s: State):
        stage.get()("supervisor")
        plan = None
        if cancel := self.run.w.settings.get("cancel_prompt"):
            result = approvals.decide_and_resume(
                self.run.engine,
                Actor.customer(self.run.principal),
                cancel["id"],
                "cancel",
                cancel["version"],
                "Customer cancelled the refund in chat.",
            )
            plan = Plan(tasks=[], question=f"Refund {result.status.lower()}. No refund was issued.")
        elif self.extended and self.run.principal.user_id:
            from src.knowledge.planning import plan_policy

            plan = plan_policy(self.run, s)
        if plan:
            meta, usage, error = (
                {
                    "route": "CLARIFICATION"
                    if plan.question
                    else "MULTI_INTENT_PLANNING"
                    if len(plan.tasks) > 1
                    else "DIRECT_READ",
                    "reason": "cancel_refund" if cancel else "policy_scope",
                },
                {},
                None,
            )
        else:
            plan, meta, usage, error = supervise(self.run, s, self.providers, self.force_model)
        return dict(
            plan=[t.model_dump() for t in plan.tasks],
            pending=list(range(len(plan.tasks))),
            intents=[t.tool for t in plan.tasks],
            status="executing",
            question=plan.question,
            refund_choice=plan.refund_choice,
            loose_detail=plan.loose_detail,
            refund_draft=plan.refund_draft.model_dump() if plan.refund_draft else None,
            model=meta,
            usage=usage,
            error=error,
        )

    def dispatch(self, s: State):
        stage.get()("dispatch")
        if s["status"] != "executing":
            raise ValueError("invalid transition")
        if s["question"] or not s["pending"]:
            return {"ready": []}
        tasks = Plan.model_validate({"tasks": s["plan"]}).tasks
        completed = {r["index"] for r in s["results"]}
        pending = [i for i in s["pending"] if i not in completed]
        if not pending:
            return {"ready": [], "pending": []}
        ready = [i for i in pending if set(tasks[i].after) <= completed]
        if not ready:
            return dict(error="loop", ready=[])
        run = self.run
        remaining = run.remaining()
        wave = [i for i in ready if tasks[i].tool not in WRITES] or ready[:1]
        if run.mode == "single":
            wave = wave[:1]
        error = run.spend("iterations", f"wave:{s['iteration']}")
        if error:
            return dict(ready=[], error=error, pending=pending)
        return dict(ready=wave, iteration=s["iteration"] + 1, pending=pending, remaining=remaining)

    def route(self, s: State):
        if not s["ready"]:
            return "review"
        jobs = []
        for i in s["ready"]:
            task = Task.model_validate(s["plan"][i])
            if task.tool in {"propose", "pay"}:
                authorized = rules(self.run, s)
                if not authorized or task not in authorized.tasks:
                    raise ValueError("unauthorized mutation")
            if task.tool == "settle" and not self.run.w.settings["command"]:
                raise ValueError("unauthorized mutation")
            deps = [r for r in s["results"] if r["index"] in task.after]
            node = "generalist" if self.run.mode == "single" else task.agent
            jobs.append(
                Send(
                    node,
                    dict(
                        index=i, task=task.model_dump(), deps=deps, agent=node, wave=s["iteration"]
                    ),
                )
            )
        return jobs

    def worker(self, job):
        start = perf_counter()
        task = Task.model_validate(job["task"])
        index = job["index"]
        run = self.run
        check_tool(run, task)
        if job["agent"] != ("generalist" if run.mode == "single" else task.agent):
            raise ValueError("invalid specialist")
        result = Result(
            index=index, wave=job["wave"], task=task, agent=job["agent"], status="failed"
        )
        if any(r["status"] != "ok" or r["data"].get("eligible") is False for r in job["deps"]):
            result.status = "blocked"
            result.category = "dependency"
        elif (
            task.tool in WRITES
            and run.w.generation > 1
            and (receipt := specialists.committed(run, task))
        ):
            # Recovery reads cannot issue a new write, even after the deadline.
            result.data = receipt
            result.evidence = [
                f"refund.{receipt['refund_id']}"
                if "refund_id" in receipt
                else f"order.{task.order_id}"
            ]
            result.status = "ok"
        elif task.tool == "escalate":
            result.status = "insufficient"
            result.category = "human_requested"
        else:
            for attempt in range(run.limits.retries + 1):
                result.retries = attempt
                error = run.spend("tools", f"task:{index}")
                if error:
                    result.category = error
                    break
                try:
                    if task.tool in WRITES:
                        data = specialists.mutate(run, task)
                        result.data = data
                        result.evidence = [
                            f"refund.{data['refund_id']}"
                            if "refund_id" in data
                            else f"order.{task.order_id}"
                        ]
                        result.status = "ok"
                    else:
                        data, refs, status, result.telemetry = read(run, task, self.policy_reader())
                        if now() >= run.w.deadline:
                            result.category = "deadline"
                            break
                        result.data, result.evidence, result.status = data, refs, status
                    result.category = result.telemetry.get("failure")
                    break
                except ServiceError as exc:
                    result.category = exc.category
                    result.telemetry = {
                        "backend": "mcp",
                        "failure": exc.category,
                        "discovery": "failed" if "discovery" in exc.category else "unavailable",
                    }
                    break
                except (TimeoutError, DatabaseOperationError) as exc:
                    result.category = "timeout" if isinstance(exc, TimeoutError) else "storage"
                except ResourceNotFoundError:
                    result.status = "denied"
                    result.category = "unavailable"
                    break
                except ReviewRequired:
                    result.status = "insufficient"
                    result.category = "manual_investigation"
                    break
                except (BusinessError, ValidationError):
                    result.status = "blocked"
                    result.category = "business_rule"
                    break
                except Exception:
                    result.category = "specialist_failure"
                    break
        result.duration_ms = round((perf_counter() - start) * 1000, 2)
        return {"results": [result.model_dump()]}

    def join(self, s: State):
        done = {r["index"] for r in s["results"]}
        if not set(s["ready"]) <= done:
            raise ValueError("incomplete wave")
        return {"pending": [i for i in s["pending"] if i not in done]}

    def review(self, s: State):
        stage.get()("review")
        if s["model"].get("route") == "OUT_OF_SCOPE":
            return dict(
                reply="I can only help with store orders, payments, returns and store policies.",
                status="blocked",
            )
        if s["question"]:
            if self.run.w.settings.get("cancel_prompt") or (
                s.get("awaiting_refund") and STOP.fullmatch(clean(s["message"]))
            ):
                return dict(reply=s["question"], status="completed")
            return dict(reply=s["question"], status="clarify")
        results = [Result.model_validate(r) for r in s["results"]]
        tasks = [Task.model_validate(t) for t in s["plan"]]
        for i in s["pending"]:
            t = tasks[i]
            results.append(
                Result(
                    index=i,
                    task=t,
                    agent="generalist" if self.run.mode == "single" else t.agent,
                    status="failed",
                    category=s["error"] or "budget",
                )
            )
        results.sort(key=lambda r: r.index)
        reply = verify(tasks, results)
        if s.get("refund_choice") and results[0].status == "ok" and results[0].data.get("eligible"):
            order = tasks[0].order_id
            question = f'Would you like a full or partial refund for order {order}? Reply "full" or give an exact USD amount.'
            return dict(
                status="clarify",
                question=question,
                reply=f"{reply} {question}",
                refund_draft=RefundDraft(
                    refund_order=order, reason=reason_category(s["message"])
                ).model_dump(),
            )
        if s["model"].get("version") == "v3":
            from src.workflows.verification import render

            reply = render(results, [f"E{i + 1}" for i in range(len(results))])
        issue = s["error"] or next(
            (
                r.category or r.task.tool
                for r in results
                if r.status in {"failed", "insufficient"}
                or (r.status == "ok" and r.task.tool in {"investigate", "reconcile", "replacement"})
            ),
            None,
        )
        if (
            "cancel" in s["intents"]
            and "eligibility" in s["intents"]
            and all(r.status == "ok" for r in results)
        ):
            issue = "cancellation_review"
        status = "completed"
        if issue:
            status = "partial" if any(r.status == "ok" for r in results) else "escalated"
        elif any(r.status != "ok" for r in results):
            status = "partial" if any(r.status == "ok" for r in results) else "blocked"
        model, usage = s["model"], s["usage"]
        from src.workflows.inference import Inference, compose

        provider = self.providers[0]
        if (
            isinstance(provider, Inference)
            and provider.settings.version != "v3"
            and provider.calls
            and not self.extended
            and not s["error"]
            and any(r.status == "ok" for r in results)
            and not any(r.task.tool in WRITES for r in results)
        ):
            reply = compose(self.run, provider, results, reply, issue)
            model, usage = provider.trace()
        if s.get("revision") and not any(r.data.get("approval_id") for r in results):
            reply += " I couldn't replace the earlier request. Check its status in Refund requests."
        return dict(
            model=model,
            usage=usage,
            reply=reply,
            status=status,
            error=issue,
            results=[r.model_dump() for r in results if r.index in s["pending"]],
        )

    def escalate(self, s: State):
        start = perf_counter()
        tid = specialists.ticket(
            self.run, [Result.model_validate(r) for r in s["results"]], s["error"]
        )
        return dict(
            ticket_id=tid,
            ticket_ms=round((perf_counter() - start) * 1000, 2),
            reply=s["reply"] + f" Support ticket #{tid} is open for review.",
        )

    def finish(self, s: State):
        events = []
        retries = (
            sum(c["retry"] > 0 for c in s["model"]["calls"])
            if "calls" in s["model"]
            else max(0, s["model"].get("attempts", 0) - 1)
        )
        for raw in s["results"]:
            r = Result.model_validate(raw)
            retries += r.retries
            events.append(
                dict(
                    wave=r.wave,
                    agent=r.agent,
                    intent=r.task.tool,
                    tool=r.task.tool,
                    status=r.status,
                    order_id=r.task.order_id,
                    topic=r.task.topic,
                    amount=r.task.amount,
                    duration_ms=r.duration_ms,
                    retries=r.retries,
                    category=r.category,
                    evidence=r.evidence,
                    execution={
                        **r.telemetry,
                        "authorization": "denied" if r.status == "denied" else "checked",
                        "backend": r.telemetry.get("backend", "direct"),
                    },
                    after=r.task.after,
                )
            )
        if s.get("ticket_id"):
            events.append(
                dict(
                    agent="escalate",
                    intent="handoff",
                    tool="open_ticket",
                    status="ok",
                    duration_ms=s["ticket_ms"],
                    retries=0,
                    category=s["error"],
                )
            )
        aid = next(
            (r["data"]["approval_id"] for r in s["results"] if r["data"].get("approval_id")), None
        )
        elapsed = round((now() - self.run.w.created_at).total_seconds() * 1000, 2)
        return dict(
            approval_id=aid,
            events=events,
            latency_ms=elapsed,
            retries=retries,
            remaining=self.run.remaining(),
        )

    def human_review(self, s: State):
        aid = s["approval_id"]
        # The interrupt value is only a wake-up signal. Authorization comes from SQL.
        interrupt({"approval_id": aid})
        start = perf_counter()
        a = approvals.execute_approval(self.run, aid)
        success = a.status == "COMPLETED"
        receipt = None
        if success:
            receipt = dict(
                refund_id=a.refund_id,
                order_id=a.order_id,
                amount=f"{a.amount:.2f}",
                currency=a.currency,
            )
            reply = f"Order {a.order_id}: synthetic refund #{a.refund_id} completed for {a.amount:.2f} {a.currency}."
        else:
            outcome = a.outcome.strip()
            if not outcome.endswith((".", "!", "?")):
                outcome += "."
            reply = f"Order {a.order_id}: refund {a.status.lower().replace('_', ' ')}. {outcome} No refund was issued."
        duration = round((perf_counter() - start) * 1000, 2)
        event = dict(
            agent="refund",
            intent="review",
            tool="approval_result",
            status=a.status,
            duration_ms=duration,
            retries=0,
        )
        return dict(
            status="completed" if success else "blocked",
            reply=reply,
            receipt=receipt,
            approval_status=a.status,
            events=s["events"] + [event],
            latency_ms=s["latency_ms"] + duration,
        )

    def execute(self):
        b = StateGraph(State)
        b.add_node("supervisor", self.supervisor)
        b.add_node("dispatch", self.dispatch)
        b.add_node("join", self.join)
        b.add_node("review", self.review)
        b.add_node("handoff", self.escalate)
        b.add_node("finish", self.finish)
        for name in ("order", "refund", "payment", "faq", "escalate", "generalist"):
            b.add_node(name, self.worker)
            b.add_edge(name, "join")
        b.add_edge(START, "supervisor")
        b.add_edge("supervisor", "dispatch")
        b.add_conditional_edges("dispatch", self.route)
        b.add_conditional_edges("join", lambda s: "dispatch" if s["pending"] else "review")
        b.add_conditional_edges(
            "review", lambda s: "handoff" if s["error"] and not s["question"] else "finish"
        )
        b.add_edge("handoff", "finish")
        b.add_node("human_review", self.human_review)
        b.add_conditional_edges("finish", lambda s: "human_review" if s.get("approval_id") else END)
        b.add_edge("human_review", END)
        graph = b.compile(checkpointer=self.saver)
        config = {
            "configurable": {"thread_id": self.run.w.id},
            "recursion_limit": 110,
            "max_concurrency": 5,
        }
        saved = self.saver.get_tuple(config)
        state = graph.invoke(None if saved else self.run.initial(), config, durability="sync")
        if state and state.get("__interrupt__"):
            aid = state["approval_id"]
            if revision := self.run.w.settings.get("revision"):
                # Reconcile the old interrupt only after both database changes committed.
                approvals.resume_review(
                    self.run.engine, Actor.customer(self.run.principal), revision["id"]
                )
            if approvals.bind_interrupt(self.run, aid) == "PENDING":
                state.update(status="waiting", approval_status="PENDING")
            else:
                state = graph.invoke(Command(resume=True), config, durability="sync")
                if state.get("__interrupt__"):
                    raise ValueError("Resume was not consumed")
        if not state or "reply" not in state:
            raise ValueError("invalid terminal state")
        return state
