"""Auditable structured inference. No implicit provider switches or model downloads."""

import json
import os
import re
import time
from typing import Literal
from uuid import uuid4

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from src.database.models import now
from src.workflows import gateway, prompts
from src.workflows.types import AGENTS, GLOBAL, TOPICS, Plan, Read, Strict, Task


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    provider: Literal["ollama", "groq", "offline"] = "ollama"
    model: str = Field(min_length=1, max_length=100, pattern=r"^[a-zA-Z0-9_.:-]+$")
    temperature: float = Field(default=0, ge=0, le=2)
    max_tokens: int = Field(default=192, ge=32, le=1024)
    timeout: float = Field(default=60, gt=0, le=600)
    retries: int = Field(default=0, ge=0, le=5)
    structured: Literal["schema", "json", "tools"] = "schema"
    version: Literal["v1", "v2", "v3"] = "v1"
    routing: Literal["supervised", "hybrid"] = "supervised"
    port: int = Field(default=11434, ge=1, le=65535)

    @model_validator(mode="after")
    def local_only(self):
        if self.provider == "ollama" and re.search(r"(?:cloud|remote)$", self.model, re.I):
            raise ValueError("Local model required")
        if self.routing == "hybrid" and self.version != "v3":
            raise ValueError("Hybrid requires v3")
        if self.version not in prompts.VERSIONS:
            raise ValueError("Unknown prompt")
        return self

    @classmethod
    def configured(cls, provider):
        hybrid = os.getenv("RESOLVE_INFERENCE") == "hybrid"
        return cls(
            routing="hybrid" if hybrid else "supervised",
            version="v3" if hybrid else os.getenv("RESOLVE_LLM_VERSION", "v1"),
            provider=provider,
            model=os.getenv(provider.upper() + "_MODEL", ""),
            **{
                key: os.environ["RESOLVE_LLM_" + key.upper()]
                for key in cls.model_fields
                if key not in {"provider", "model", "version", "routing"}
                and "RESOLVE_LLM_" + key.upper() in os.environ
            },
        )


class Response(BaseModel):
    provider: str
    model: str
    request_id: str = Field(default_factory=lambda: uuid4().hex)
    stage: str
    health: str | None = None
    selection: str | None = None
    retry_after: float = 0
    sent: bool = False
    actual: bool = False
    text: str = Field(default="", repr=False, exclude=True)
    structured: dict | None = Field(default=None, repr=False, exclude=True)
    tool_calls: list = Field(default_factory=list, repr=False, exclude=True)
    input_tokens: int | None = None
    output_tokens: int | None = None
    total_tokens: int | None = None
    latency_ms: float = 0
    inference_ms: float | None = None
    load_ms: float | None = None
    retry: int = 0
    fallback: bool = False
    repaired: bool = False
    error: str | None = None
    unsupported: bool = False
    decision_tools: list[str] = Field(default_factory=list)
    decision_domains: list[str] = Field(default_factory=list)
    simulated: bool = False
    changed_wording: bool = False
    validation_type: str | None = None
    validation_field: str | None = None
    prompt_ms: float | None = None
    generation_ms: float | None = None
    truncated: bool | None = None


class Step(Strict):
    tool: Read | Literal["request_refund", "clarify"]
    order_id: int | None = Field(default=None, ge=1, le=2147483647)
    topic: TOPICS | None = None
    after: list[int] = Field(default_factory=list, max_length=7)
    amount: str | None = Field(default=None, pattern=r"^[0-9]{1,12}(?:\.[0-9]{1,2})?$")
    agent: Literal["order", "refund", "payment", "faq", "escalate"] | None = None


class Decision(Strict):
    tasks: list[Step] = Field(min_length=1, max_length=8)


class Answer(Strict):
    reply: str = Field(min_length=1, max_length=4000)


def schema(stage, version="v1", payload=None):
    if version == "v3" and stage == "plan":
        from src.workflows.hybrid import contract

        return contract(payload)
    if stage == "answer":
        return Answer.model_json_schema()
    # Compact form of the wire schema for local grammar generation.
    props = dict(
        tool=dict(
            type="string",
            enum=[k for k in AGENTS if k not in {"pay", "settle", "propose"}]
            + ["request_refund", "clarify"],
        ),
        order_id={"type": "integer"},
        topic=dict(type="string", enum=list(TOPICS.__args__)),
        amount={"type": "string"},
        after=dict(type="array", items={"type": "integer"}),
    )
    required = ["tool"]
    if version == "v2":
        from src.workflows.planner import ID

        props = {"agent": dict(type="string", enum=sorted(set(AGENTS.values()))), **props}
        required.insert(0, "agent")
        if payload and not payload.get("last_order") and not ID.search(payload["message"]):
            props.pop("order_id")
    return dict(
        type="object",
        properties=dict(
            tasks=dict(
                type="array",
                minItems=1,
                maxItems=8,
                items=dict(
                    type="object", properties=props, required=required, additionalProperties=False
                ),
            )
        ),
        required=["tasks"],
        additionalProperties=False,
    )


def parse(resp, data, version="v1"):
    local = resp.provider == "ollama"
    if local and data.get("model") not in (resp.model, resp.model + ":latest"):
        raise ValueError("wrong model")
    msg = data["message"] if local else data["choices"][0]["message"]
    resp.actual = True
    usage = data if local else data.get("usage") or {}

    def count(key):
        n = usage.get(key)
        return n if type(n) is int and n >= 0 else None

    resp.input_tokens = count("prompt_eval_count" if local else "prompt_tokens")
    resp.output_tokens = count("eval_count" if local else "completion_tokens")
    resp.total_tokens = count("total_tokens")
    if resp.input_tokens is not None and resp.output_tokens is not None:
        resp.total_tokens = resp.input_tokens + resp.output_tokens
    if local:
        if count("load_duration") is not None:
            resp.load_ms = round(count("load_duration") / 1e6, 3)
        if count("eval_duration") is not None and count("prompt_eval_duration") is not None:
            resp.prompt_ms = round(count("prompt_eval_duration") / 1e6, 3)
            resp.generation_ms = round(count("eval_duration") / 1e6, 3)
            resp.inference_ms = round(
                (count("eval_duration") + count("prompt_eval_duration")) / 1e6, 3
            )
    if local and data.get("done_reason"):
        resp.truncated = data["done_reason"] == "length"
    resp.tool_calls = msg.get("tool_calls") or []
    if resp.tool_calls:
        if len(resp.tool_calls) != 1 or resp.tool_calls[0]["function"]["name"] != resp.stage:
            resp.error = "unsupported_tool"
            return
        raw = resp.tool_calls[0]["function"]["arguments"]
        resp.text = json.dumps(raw) if isinstance(raw, dict) else raw
    else:
        resp.text = msg["content"]
    text = resp.text.strip()
    if text.startswith("```json") and text.endswith("```"):
        resp.repaired = True
        text = text[7:-3].strip()
    if version == "v3" and resp.stage == "plan":
        values = json.loads(text)
        if not isinstance(values, dict) or resp.truncated:
            raise ValueError("invalid plan object")
        resp.structured = values
        return
    resp.structured = (
        (Decision if resp.stage == "plan" else Answer).model_validate_json(text).model_dump()
    )


class Inference:
    def __init__(self, settings, transport=None, router=None):
        self.router = router or gateway.Gateway(
            gateway.Route(settings), circuits=gateway.Circuits() if transport is not None else None
        )
        self.settings = settings
        self.calls = []
        self.transport = transport
        self.name = settings.model

    def request(self, stage, system, payload, timeout, retry=0):
        cfg = self.settings
        resp = Response(provider=cfg.provider, model=cfg.model, stage=stage, retry=retry)
        self.calls.append(resp)
        start = time.perf_counter()
        try:
            if cfg.provider == "offline":
                resp.error = "offline"
                return resp
            headers = {}
            body = dict(
                model=cfg.model,
                stream=False,
                messages=[
                    dict(role="system", content=system),
                    dict(
                        role="user",
                        content=json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
                    ),
                ],
            )
            spec = schema(stage, cfg.version, payload)
            if cfg.provider == "groq":
                key = os.getenv("GROQ_API_KEY")
                if not key:
                    resp.error = "missing_credentials"
                    return resp
                headers["Authorization"] = "Bearer " + key
                url = "https://api.groq.com/openai/v1/chat/completions"
                body.update(temperature=cfg.temperature, max_tokens=cfg.max_tokens)
                if cfg.structured == "schema":
                    body["response_format"] = dict(
                        type="json_schema", json_schema=dict(name=stage, schema=spec)
                    )
                if cfg.structured == "json":
                    body["response_format"] = {"type": "json_object"}
            else:
                url = f"http://127.0.0.1:{cfg.port}/api/chat"
                body.update(
                    options=dict(
                        seed=42,
                        temperature=cfg.temperature,
                        num_ctx=2048,
                        num_thread=2,
                        num_predict=cfg.max_tokens,
                    )
                )
                if cfg.structured != "tools":
                    body["format"] = spec if cfg.structured == "schema" else "json"
            if cfg.structured == "tools":
                body["tools"] = [
                    dict(
                        type="function",
                        function=dict(
                            name=stage, description="Submit the validated " + stage, parameters=spec
                        ),
                    )
                ]
                body["messages"][0]["content"] += " Call " + stage + " exactly once."
            with httpx.Client(timeout=timeout, trust_env=False, transport=self.transport) as http:
                resp.sent = True
                r = http.post(url, json=body, headers=headers)
            if r.status_code in (429, 503):
                resp.retry_after = gateway.retry_after(r.headers.get("Retry-After"))
            if r.is_error:
                resp.error = {
                    400: "unsupported_capability",
                    404: "missing_model",
                    429: "rate_limit",
                    401: "missing_credentials",
                }.get(r.status_code, "provider_failure")
            else:
                parse(resp, r.json(), cfg.version)
                if cfg.structured == "tools" and not resp.tool_calls:
                    resp.error = "unsupported_tool"
        except (TimeoutError, httpx.TimeoutException):
            resp.error = "timeout"
        except httpx.HTTPError:
            resp.error = "provider_failure"
        except ValidationError as exc:
            detail = exc.errors(include_input=False, include_context=False, include_url=False)[0]
            resp.validation_type = detail["type"]
            safe = {"tasks", "tool", "order_id", "topic", "after", "amount", "agent", "reply"}
            resp.validation_field = next(
                (k for k in reversed(detail["loc"]) if k in safe), "object"
            )
            resp.error = "invalid_output"
        except (TypeError, KeyError, IndexError, ValueError, AttributeError) as exc:
            resp.validation_type = type(exc).__name__
            resp.validation_field = "envelope"
            resp.error = "invalid_output"
        finally:
            if self.transport is not None:
                resp.simulated = True
                resp.actual = False
            resp.latency_ms = round((time.perf_counter() - start) * 1000, 2)
        return resp

    def generate(self, run, stage, instructions, payload):
        previous = None
        for attempt in range(min(self.settings.retries, run.limits.retries) + 1):
            error = run.spend("models", stage + "_attempts")
            if error:
                resp = Response(
                    provider=self.settings.provider, model=self.name, stage=stage, error=error
                )
                self.calls.append(resp)
                return resp
            remaining = (run.w.deadline - now()).total_seconds()
            route, reason = self.router.select(stage, payload, remaining, previous)
            if route is None:
                resp = Response(
                    provider=self.settings.provider,
                    model=self.name,
                    stage=stage,
                    error=reason,
                    retry=attempt,
                    health="open" if reason == "circuit_open" else None,
                )
                self.calls.append(resp)
                return resp
            cfg = route.target
            timeout = min(cfg.timeout, remaining)
            client = self if cfg == self.settings else Inference(cfg, self.transport)
            try:
                resp = client.request(stage, instructions, payload, timeout, attempt)
            except Exception:
                self.router.circuits.record(route.key, "provider_failure")
                raise
            if client is not self:
                self.calls.append(resp)
            resp.selection = reason
            resp.health = self.router.circuits.record(route.key, resp.error, resp.retry_after)
            previous = route.key
            if now() >= run.w.deadline:
                resp.error = "deadline"
                break
            if resp.retry_after and not self.router.alternate:
                break
            if resp.error in gateway.TRANSIENT and attempt < min(
                self.settings.retries, run.limits.retries
            ):
                time.sleep(min(0.03 * 2**attempt, max(0, (run.w.deadline - now()).total_seconds())))
            if now() >= run.w.deadline:
                resp.error = "deadline"
            if resp.error not in {"timeout", "provider_failure", "invalid_output", "rate_limit"}:
                break
        return resp

    def trace(self):
        calls = [r.model_dump() for r in self.calls]
        usage = {
            k: sum(c[k] for c in calls)
            for k in ("input_tokens", "output_tokens", "total_tokens")
            if calls and all(c[k] is not None for c in calls)
        }
        return dict(
            name=self.name,
            provider=self.settings.provider,
            version=self.settings.version,
            routing=self.settings.routing,
            attempts=len(calls),
            calls=calls,
        ), usage


def validated(run, state, decision):
    from decimal import Decimal

    from src.workflows.planner import ASK, ID, rules

    ids = {int(x) for x in ID.findall(state["message"])}
    if not ids and state["last_order"]:
        ids.add(state["last_order"])
    tasks = []
    for i, step in enumerate(decision.tasks):
        if len(set(step.after)) != len(step.after) or any(n < 0 or n >= i for n in step.after):
            raise ValueError()
        if step.order_id and step.order_id not in ids:
            raise ValueError()
        if step.tool == "request_refund":
            # No writable model arguments. Require exact independent command agreement.
            approved = rules(run, state)
            if (
                len(decision.tasks) != 1
                or step.after
                or step.topic
                or step.agent not in (None, "refund")
                or not approved
            ):
                raise ValueError()
            proposal = next((t for t in approved.tasks if t.tool == "propose"), None)
            if (
                not proposal
                or proposal.order_id != step.order_id
                or (proposal.amount is None) != (step.amount is None)
            ):
                raise ValueError()
            if step.amount and Decimal(proposal.amount) != Decimal(step.amount):
                raise ValueError()
            return approved
        if step.amount is not None:
            raise ValueError()
        if step.tool == "clarify":
            if len(decision.tasks) > 1 or step.topic or step.agent not in (None, "escalate"):
                raise ValueError()
            return Plan(tasks=[], question="Which order and operation do you need help with?")
        task = Task(tool=step.tool, order_id=step.order_id, topic=step.topic, after=step.after)
        if step.agent and step.agent != task.agent:
            raise ValueError()
        tasks.append(task)
    missing = any(t.tool not in GLOBAL and not t.order_id for t in tasks)
    return Plan(tasks=tasks, question=ASK if missing else None)


def supervise_live(run, state, provider):
    payload = dict(
        message=state["message"],
        last_order=state["last_order"],
        pending=[t["tool"] for t in state["awaiting"]],
    )
    r = provider.generate(run, "plan", prompts.VERSIONS[provider.settings.version], payload)
    if not r.error:
        try:
            decision = Decision.model_validate(r.structured)
            r.decision_tools = [t.tool for t in decision.tasks]
            r.decision_domains = [t.agent for t in decision.tasks if t.agent]
            if provider.settings.version == "v2" and len(r.decision_domains) != len(decision.tasks):
                raise ValueError()
            plan = validated(run, state, decision)
            return plan, *provider.trace(), None
        except ValueError as exc:
            r.validation_type = "business_constraint"
            r.validation_field = "tasks"
            if isinstance(exc, ValidationError):
                r.validation_type = exc.errors(include_input=False)[0]["type"]
            r.error = "invalid_plan"
    r.fallback = True
    return Plan(tasks=[Task(tool="escalate")]), *provider.trace(), r.error


def alternatives(result):
    from src.workflows.verification import statement

    text = statement(result)
    variants = [text]
    if result.status == "ok" and result.task.tool == "status":
        variants.append(f"Order {result.task.order_id} is {result.data['status']}.")
    elif result.status == "ok" and result.task.tool == "payment":
        variants.append(
            f"Payment for order {result.task.order_id}: {result.data['payment']}, {result.data['amount']} {result.data['currency']}."
        )
    return variants


def grounded(reply, blocks):
    """Accept every verified block once, including its citation. No extra claims."""
    for prefix in ("Here is what I found. ", "Thanks for checking. "):
        if reply.startswith(prefix):
            reply = reply[len(prefix) :]
            break
    remaining = blocks.copy()
    while remaining:
        found = next(
            ((b, v) for b in remaining for v in b if reply == v or reply.startswith(v + " ")), None
        )
        if not found:
            return False
        block, v = found
        reply = reply[len(v) :].lstrip(" ")
        remaining.remove(block)
    return not reply


def compose(run, provider, results, verified, issue):
    blocks = [alternatives(r) for r in results]
    instructions = prompts.response(provider.settings.version) + (
        " " + prompts.ESCALATION if issue else ""
    )
    r = provider.generate(run, "answer", instructions, dict(blocks=blocks))
    if not r.error:
        candidate = r.structured["reply"]
        if grounded(candidate, blocks):
            r.changed_wording = candidate != verified
            return candidate
        r.unsupported = True
        r.error = "unsupported_claim"
    r.fallback = True
    return verified
