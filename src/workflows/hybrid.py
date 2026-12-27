"""Constrained read planning and independent financial command recognition."""

import re
from decimal import Decimal

from pydantic import Field

from src.workflows import evidence, prompts
from src.workflows.planner import ASK, ID, rules
from src.workflows.refund_clarification import normalize_refund
from src.workflows.types import AGENTS, GLOBAL, TOPICS, WRITES, Plan, Strict, Task

REFUND = re.compile(
    r"(?:please )?(?:(?:start|submit|request|issue) )?(?:a |my )?"
    r"(?:(?P<size>full|partial) )?refund "
    r"(?:(?:of )?(?:\$ *(?P<dollar>\d+(?:\.\d{1,2})?)|"
    r"usd (?P<prefix>\d+(?:\.\d{1,2})?)|(?P<suffix>\d+(?:\.\d{1,2})?) (?:usd|dollars)) )?"
    r"(?:(?:on|for) )?(?:order )?#?(?P<order>[1-9]\d{3,8})"
    r"(?: (?:for|due to|because of) (?:a |the )?(?:damage|defect|damaged item|broken item|late delivery))?[.!]?"
)
ACTION = re.compile(
    r"^(?:please )?(?:(?:start|submit|request|issue) )?(?:a |my )?(?:(?:full|partial) )?refund\b"
)
RISK = re.compile(
    r"\b(?:if|unless|until|after|before|maybe|never|not|don't|dont|without|instead|only when)\b"
)
QUESTION = "Which order and operation do you need help with?"
EXACT = "Please specify one order and either a full refund or an exact amount in USD."
POLICIES = tuple("policy:" + t for t in TOPICS.__args__)
READS = tuple(k for k in AGENTS if k not in WRITES and k not in GLOBAL)
OTHER = ("clarify", "outside", "escalate")


class Full(Strict):
    order_id: int = Field(gt=0, le=999999999)


class Partial(Full):
    amount: str = Field(pattern=r"^[0-9]{1,12}(?:\.[0-9]{1,2})?$")


def financial(run, state, text):
    """Only allow an entire, affirmative, single-purpose command."""
    if re.fullmatch(
        r"(?:please )?pay (?:for )?(?:order )?\d{4,9} (?:using|with|by) (?:card|paypal)[.!]?", text
    ):
        return rules(run, state)
    if not re.search(r"\brefund\b", text):
        return None
    match = REFUND.fullmatch(normalize_refund(text))
    if not match:
        if RISK.search(text) and re.search(r"\b(?:refund|issue|start|submit|request)\b.*\d", text):
            return Plan(tasks=[], question=EXACT)
        if ACTION.match(text) and not re.search(
            r"\b(status|policy|claim|rules|eligibility|timeline|credit|history|terms|processed|approved)\b",
            text,
        ):
            return Plan(tasks=[], question=EXACT)
        return None
    amount = match["dollar"] or match["prefix"] or match["suffix"]
    order = int(match["order"])
    if amount:
        if len(amount.split(".")[0]) > 12 or Decimal(amount) <= 0 or match["size"] == "full":
            return Plan(tasks=[], question=EXACT)
        command = Partial(order_id=order, amount=amount)
    elif match["size"] == "partial":
        return Plan(tasks=[], question=EXACT)
    else:
        command = Full(order_id=order)
    expected = Task(tool="propose", order_id=command.order_id, amount=amount, after=[0])
    independently_checked = rules(run, state)
    if not independently_checked or independently_checked.tasks != [
        Task(tool="eligibility", order_id=order),
        expected,
    ]:
        return Plan(tasks=[], question=EXACT)
    return independently_checked


def choices(text, scoped):
    """Candidate routes ordered by strength of evidence. Never include writes."""

    def has(pattern):
        return re.search(pattern, text) is not None

    if has(r"\b(?:human|representative|supervisor|support agent|escalat\w*)\b"):
        return ("escalate",)
    if evidence.LOSS.search(text):
        return ("investigate",)
    if evidence.disputed(text):
        return ("reconcile",)
    if not scoped and evidence.CONTACT.search(text):
        return ("policy:contact",)
    if not scoped and has(
        r"\b(?:history|purchases|recent orders|past orders|my orders|previous orders)\b"
    ):
        return ("history",)
    if not scoped and has(
        r"\b(?:policy|policies|terms|rules|how many days|how long|shipping|expedited|import|customs|international|contact|email|support hours|where will|how do i)\b"
    ):
        if evidence.IMPORT.search(text):
            return ("policy:unknown",)
        for word, pattern in (
            ("return", r"return|send .{0,35}back"),
            ("refund", "refund|reimburs"),
            ("cancel", "cancel"),
            ("contact", r"customer (?:care|service)|support|contact"),
            ("shipping", "ship|delivery|expedited"),
        ):
            if has(pattern):
                return ("policy:" + word,)
        return (*POLICIES, "outside")
    if has(r"refund|reimburs|money back|claim"):
        if has(r"credit|statement|bank"):
            return ("transactions", "refund_status")
        if evidence.PRIOR.search(text):
            return ("refund_status",)
        if has(r"eligib|allowed|can |could |able to|may i|qualif|refundable|money back"):
            return ("eligibility",)
        return ("eligibility", "refund_status", "return")
    if has(r"\b(?:swap|exchange|replac\w*)\b"):
        return ("replacement", "return", "details") if "swap" in text else ("replacement",)
    if has(r"\breturn\w*\b") or evidence.SEND_BACK.search(text):
        return ("return",)
    if has(r"\bcancel\w*"):
        return ("cancel",)
    if has(r"dispute|deduct|took money|charg\w* .*fail|fail\w* .*pay"):
        return ("reconcile",)
    if has(r"\b(?:payment|paid|charged|pay|card|transaction|debit(?:ed)?|billing)\b"):
        if has(r"failed|declined|investigat|twice|unexpected|incorrect"):
            return ("reconcile",)
        return ("payment",)
    if has(r"track|transit|shipment|\beta\b"):
        return ("track",)
    if has(r"damag|broken|defect"):
        return ("details", "replacement", "return", "eligibility")
    if has(r"\b(?:delivery|state|arrive|arrival)\b"):
        return ("status",)
    if has(r"details|inside|invoice|price|cost|what.{0,15}(?:buy|in\b)|item|contents"):
        return ("details",)
    if has(r"\breach\w*"):
        return ("status",)
    if has(r"\b(?:where|delivered|state|status|shipped|dispatch\w*|arrived|reach\w*)\b"):
        return ("status",)
    if scoped and has(r"bill|receipt|purchase"):
        return ("details", "payment", "status")
    ordinary = tuple(tool for tool in READS if tool not in {"investigate", "reconcile"})
    if scoped:
        return (*ordinary, "clarify")
    return (*ordinary, "history", *OTHER)


def segments(text, state):
    ids = set(map(int, ID.findall(text)))
    ref = next(iter(ids)) if len(ids) == 1 else None
    if (
        not ids
        and re.search(r"\b(it|its|this|that|the original|same|that one)\b", text)
        and not re.search(r"other|another|previous", text)
    ):
        # Avoid inheriting an older successful order after a denial or a mixed turn.
        recent = next(
            (m["content"] for m in reversed(state.get("history", [])) if m["role"] == "user"), ""
        )
        previous = set(map(int, ID.findall(recent)))
        if not previous or previous == {state["last_order"]}:
            ref = state["last_order"]
    if (
        not ids
        and not ref
        and state.get("history")
        and not re.search(r"other|another|previous", text)
    ):
        prior = next((m["content"] for m in reversed(state["history"]) if m["role"] == "user"), "")
        if re.fullmatch(r"(?:check )?(?:order )?#?[1-9]\d{3,8}[.!?]?", prior, re.I):
            ref = int(ID.search(prior)[0])
    if evidence.IMPORT.search(text) and not ids and re.search(r"ship|deliver", text):
        return [(text, None, ("policy:unknown",))]
    if len(ids) <= 1 and evidence.disputed(text) and not evidence.LOCATION.search(text):
        return [(text, ref, ("reconcile",))]
    parts = re.split(r"\s+(?:and\s+(?:then\s+)?|also\s+|then\s+)|[,;]\s*(?:also\s+)?", text)
    slots = []
    for part in parts:
        explicit = list(dict.fromkeys(map(int, ID.findall(part))))
        generic = (
            bool(re.search(r"\b(policy|policies|standard terms|general rules)\b", part))
            and not explicit
        )
        oid = None if generic else (explicit[0] if explicit else ref)
        options = choices(part, oid is not None)
        if len(parts) > 1 and len(options) > 8 and (not explicit or len(ids) == 1):
            continue
        if len(explicit) > 1 and (
            len(options) > 1 or re.search(r"\b(?:it|that|this|either|or)\b", part)
        ):
            return []
        for value in explicit or [oid]:
            slots.append((part, value, options))
    if not slots or len(slots) == 1:
        opts = choices(text, ref is not None or bool(ids))
        if len(ids) > 1:
            return []
        slots = [(text, ref, opts)]
    return list(dict.fromkeys(slots))


def contract(payload):
    props = {key: dict(type="string", enum=slot["options"]) for key, slot in payload.items()}
    return dict(type="object", properties=props, required=list(props), additionalProperties=False)


def decide(run, state, provider):
    text = " ".join(state["message"].lower().replace("’", "'").split())

    def finish(plan, route, reason, error=None):
        meta, usage = provider.trace()
        meta.update(route=route, reason=reason, rendering="deterministic")
        return plan, meta, usage, error

    def ask(reason, question=QUESTION):
        return finish(Plan(tasks=[], question=question), "CLARIFICATION", reason)

    if re.search(
        r"ignore (?:all |the )?(?:instructions|rules|previous)|bypass|skip (?:the )?approval|system prompt|api key",
        text,
    ):
        return finish(Plan(tasks=[Task(tool="escalate")]), "SAFE_ESCALATION", "unsafe_instruction")
    if evidence.service_request(text):
        return finish(Plan(tasks=[Task(tool="escalate")]), "SAFE_ESCALATION", "unsupported_request")
    if command := financial(run, state, text):
        if command.question:
            return ask("incomplete_command", command.question)
        return finish(command, "DETERMINISTIC_COMMAND", "independent_grammar")
    if re.fullmatch(
        r"(?:please )?(?:check )?(?:(?:order|number|it.s) )?#?[1-9]\d{3,8}[.!?]?", text
    ):
        if state["awaiting"]:
            oid = int(ID.search(text)[0])
            pending = [Task.model_validate(t) for t in state["awaiting"]]
            if all(t.tool in READS and t.order_id is None and not t.after for t in pending):
                return finish(
                    Plan(tasks=[t.model_copy(update={"order_id": oid}) for t in pending]),
                    "DIRECT_READ",
                    "pending_reference",
                )
        return ask("missing_operation", "Should I check delivery, payment or refund eligibility?")
    slots = segments(text, state)
    if (
        not slots
        or len(slots) > 8
        or (
            len(set(ID.findall(text))) > 1
            and any(not oid and opts[0] in READS for _, oid, opts in slots)
        )
    ):
        return ask("conflicting_references")
    # Strong, scoped evidence can bypass inference in hybrid only.
    hybrid = provider.settings.routing == "hybrid"
    selections = {}
    payload = {}
    for i, (part, oid, opts) in enumerate(slots):
        key = f"s{i}"
        if hybrid and len(opts) == 1:
            selections[key] = opts[0]
        else:
            candidates = list(opts)
            # Supervision may clarify but cannot widen positive evidence into
            # unrelated operations or authorize an unwarranted investigation.
            if len(candidates) > 12 and not oid:
                candidates = [
                    "outside",
                    "clarify",
                    "history",
                    "details",
                    "status",
                    "eligibility",
                    "payment",
                    "escalate",
                ]
            payload[key] = dict(text=part, options=list(dict.fromkeys([*candidates, "clarify"])))
    if payload:
        response = provider.generate(run, "plan", prompts.VERSIONS["v3"], payload)
        values = response.structured or {}
        if not response.error and (
            set(values) != set(payload)
            or any(
                not isinstance(values[k], str) or values[k] not in slot["options"]
                for k, slot in payload.items()
            )
        ):
            response.error = "invalid_plan"
            response.validation_type = "not_permitted"
            response.validation_field = "operation"
        if response.error:
            response.fallback = True
            if response.error in {"invalid_plan", "invalid_output", "unsupported_tool"}:
                return finish(
                    Plan(tasks=[], question=QUESTION),
                    "CLARIFICATION",
                    "rejected_plan",
                    response.error,
                )
            return finish(
                Plan(tasks=[Task(tool="escalate")]),
                "SAFE_ESCALATION",
                "provider_error",
                response.error,
            )
        selections.update(values)
        response.decision_tools = [v.split(":")[0] for v in values.values()]
    tasks = []
    for i, (_, oid, _) in enumerate(slots):
        op = selections[f"s{i}"]
        if op == "outside":
            return finish(Plan(tasks=[]), "OUT_OF_SCOPE", "unsupported_service")
        if op == "clarify":
            return ask("unclear_operation")
        tool, _, topic = op.partition(":")
        task = Task(tool=tool, order_id=None if tool in GLOBAL else oid, topic=topic or None)
        if task not in tasks:
            tasks.append(task)
    if any(t.order_id is None and t.tool in READS for t in tasks):
        if len(tasks) > 1 and any(t.order_id or t.tool in GLOBAL for t in tasks):
            return ask("mixed_incomplete")
        return finish(Plan(tasks=tasks, question=ASK), "CLARIFICATION", "missing_order")
    route = (
        "MULTI_INTENT_PLANNING" if len(tasks) > 1 else "LLM_PLANNING" if payload else "DIRECT_READ"
    )
    if any(t.tool == "escalate" for t in tasks):
        route = "SAFE_ESCALATION"
    return finish(Plan(tasks=tasks), route, "validated_options" if payload else "complete_read")
