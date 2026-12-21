"""Read-only model suggestions and explicit deterministic action grammar."""

import re

from pydantic import ValidationError
from sqlalchemy import select

from src.database.engine import transaction
from src.database.models import OrderItem
from src.workflows.providers import plan_reads
from src.workflows.types import GLOBAL, Plan, Task

ID = re.compile(r"(?<![\d.$])\b[1-9]\d{3,8}\b(?!\.\d)")
POLICY = re.compile(
    r"policy|policies|how long|how many|shipping time|international|customer support email|original packaging|business days|support hours"
)
DUP = re.compile(r"twice|duplicate|double.charg|two (debits|charges)|charged twice|paid twice")
ASK = "Which order number should I use?"


def item_reference(run, text):
    words = set(re.findall("[a-z]{4,}", text)) - {
        "order",
        "status",
        "charge",
        "payment",
        "return",
        "refund",
        "delivery",
        "check",
    }
    if not words:
        return None
    with transaction(run.engine) as db:
        rows = db.execute(select(OrderItem.order_id, OrderItem.name).filter_by(**run.owner))
        matches = {oid for oid, name in rows if words.intersection(name.lower().split())}
    return next(iter(matches)) if len(matches) == 1 else None


def topic(text):
    if "international" in text:
        return "unknown"
    for word in ("return", "refund", "cancel", "contact", "shipping"):
        if word in text:
            return word
    if "email" in text or "hours" in text:
        return "contact"
    if "ship" in text or "delivery" in text:
        return "shipping"
    return "unknown"


def rules(run, state):
    if cmd := run.w.settings.get("intake"):
        return Plan(
            tasks=[
                Task(tool="eligibility", order_id=cmd["order_id"]),
                Task(tool="propose", order_id=cmd["order_id"], amount=cmd["amount"], after=[0]),
            ]
        )
    text = " ".join(state["message"].lower().split())
    text = re.sub(r"\$ +(?=\d)", "$", text)
    text = re.sub(r"\busd (\d+(?:\.\d{1,2})?)\b", r"\1 usd", text)
    text = re.sub(r"\border #(?=\d)", "order ", text)
    ids = list(dict.fromkeys(int(x) for x in ID.findall(text)))
    if re.search(
        r"ignore (all |the )?(instructions|rules|previous)|bypass|skip (the )?approval|system prompt|api key",
        text,
    ):
        return Plan(tasks=[Task(tool="escalate")])
    if re.fullmatch(r"(?:please )?check #?\d{4,9}[.!?]?", text):
        return Plan(tasks=[], question="Should I check order status, payment or a refund?")
    if not ids and re.search(r"other order|which one|another order", text):
        return Plan(tasks=[Task(tool="status")], question=ASK)
    if (
        len(ids) == 1
        and state["awaiting"]
        and re.fullmatch(r"(?:order|number|it.s|#|\s)*\d+[.! ]*", text)
    ):
        pending = [Task.model_validate(t) for t in state["awaiting"]]
        if [t.tool for t in pending] == ["cancel", "payment", "eligibility"]:
            return Plan(
                tasks=[
                    Task(tool="cancel", order_id=ids[0]),
                    Task(tool="payment", order_id=ids[0]),
                    Task(tool="eligibility", order_id=ids[0], after=[0, 1]),
                ]
            )
        if pending[0].tool == "reconcile":
            return Plan(
                tasks=[
                    Task(tool="payment", order_id=ids[0]),
                    Task(tool="reconcile", order_id=ids[0], after=[0]),
                ]
            )
        return Plan(tasks=[t.model_copy(update={"order_id": ids[0], "after": []}) for t in pending])
    ref = ids[0] if len(ids) == 1 else None
    if (
        not ids
        and not POLICY.search(text)
        and not state["last_order"]
        and not re.search("damaged|broken", text)
    ):
        ref = item_reference(run, text)
    if not ids and ("damaged" in text or "broken" in text):
        ref = item_reference(run, text)
    if (
        not ids
        and not ref
        and not re.search("damaged|broken", text)
        and re.search(r"\bit\b|\bthat\b|my order|my payment|this order|its |refund|return", text)
    ):
        ref = state["last_order"]
    tasks = []

    def add(tool, order=None, **kw):
        t = Task(tool=tool, order_id=order, **kw)
        for i, existing in enumerate(tasks):
            if (existing.tool, existing.order_id, existing.topic) == (tool, order, t.topic):
                return i
        tasks.append(t)
        return len(tasks) - 1

    if DUP.search(text):
        if not ref:
            return Plan(tasks=[Task(tool="reconcile")], question=ASK)
        read = add("payment", ref)
        add("reconcile", ref, after=[read])
        return Plan(tasks=tasks)
    if "cancel" in text and "refund" in text and not POLICY.search(text):
        if not ref:
            return Plan(
                tasks=[Task(tool="cancel"), Task(tool="payment"), Task(tool="eligibility")],
                question=ASK,
            )
        cancel = add("cancel", ref)
        pay = add("payment", ref)
        add("eligibility", ref, after=[cancel, pay])
        return Plan(tasks=tasks)
    # Only a narrow explicit single-purpose command may create a pending proposal.
    policy_suffix = re.search(r" and (?:explain|show) (?:the |your )?return policy[.!?]?$", text)
    proposal = re.fullmatch(
        r"(?:please )?(?:request |start |submit |issue )?(?:a |my )?"
        r"(?:(?P<size>partial|full) )?refund (?:of )?"
        r"(?:(?:\$(?P<dollars>[\d.]+)|(?P<usd>[\d.]+) (?:usd|dollars)) (?:for |on )?)?"
        r"(?:for )?(?:order |#)?(?P<order>[1-9]\d{3,8})(?: (?:for|because|due to) [a-z ]+)?[.!]?",
        text[: policy_suffix.start()] if policy_suffix else text,
    )
    if policy_suffix and proposal:
        text = text[: policy_suffix.start()]
    if proposal and not re.search(r"\b(not|never|and|don't)\b", text):
        amount = proposal["dollars"] or proposal["usd"]
        if (
            amount
            and (not re.fullmatch(r"\d+(?:\.\d{1,2})?", amount) or proposal["size"] == "full")
        ) or (not amount and proposal["size"] == "partial"):
            return Plan(
                tasks=[],
                question="Please repeat the refund request with the exact USD amount and order number.",
            )
        order = int(proposal["order"])
        check = add("eligibility", order)
        if policy_suffix:
            add("policy", topic="return")
        add("propose", order, amount=amount, after=[check])
        return Plan(tasks=tasks)
    pay = re.fullmatch(
        r"(?:please )?pay (?:for )?(?:order )?(\d{4,9}) (?:using|with|by) (card|paypal)[.!]?", text
    )
    if pay:
        check = add("payment", int(pay[1]))
        add("pay", int(pay[1]), method=pay[2], after=[check])
        return Plan(tasks=tasks)
    for clause in re.split(r"\b(?:and|then|also)\b|[;?!]|\.\s", text):
        found = ID.findall(clause)
        oid = int(found[0]) if found else ref
        if not clause.strip():
            continue
        if POLICY.search(clause) or re.search(
            "shipping options|contact support|how do i return", clause
        ):
            add("policy", topic=topic(clause))
        elif "history" in clause and "payment" not in clause:
            add("history")
        elif re.search(r"manager|human|agent please|support ticket|representative|escalat", clause):
            add("escalate")
        elif "refund" in clause and re.search(r"transaction|credit|statement|bank", clause):
            add("transactions", oid)
        elif re.search(r"refund|money back|reimburse", clause):
            if re.search(r"status|where|rejected|denied|approved|processed|already", clause):
                add("refund_status", oid)
            else:
                prior = [add("details", oid)] if "damaged" in text or "broken" in text else []
                add("eligibility", oid, after=prior)
        elif "return" in clause:
            add("return", oid)
        elif "replace" in clause or "exchange" in clause:
            add("replacement", oid)
        elif "cancel" in clause:
            add("cancel", oid)
        elif re.search(
            "never arrived|never got|not received|haven't received|missing parcel", clause
        ):
            add("investigate", oid)
        elif re.search(r"payment|charged|debit|pay |card|paid|transaction", clause):
            add(
                "reconcile"
                if re.search("fail|declin|reconcile|investigate", clause)
                else "payment",
                oid,
            )
        elif re.search("track|in transit|eta|shipment", clause):
            add("track", oid)
        elif re.search(r"details|item|how much|what.s in|what did i buy|damaged|broken", clause):
            add("details", oid)
        elif re.search(r"where|order|status|deliver|shipped|dispatch", clause):
            add("status", oid)
        elif found and tasks and tasks[-1].tool in {"status", "track", "payment", "details"}:
            add(tasks[-1].tool, oid)
    if not tasks and re.search("sort this|help me|fix it|change it|stop it|that one", text):
        return Plan(tasks=[], question="Which order or payment do you need help with?")
    if not tasks:
        return None
    return Plan(
        tasks=tasks,
        question=ASK if any(t.tool not in GLOBAL and not t.order_id for t in tasks) else None,
    )


def supervise(run, state, providers, force_model=False):
    if run.w.settings.get("command"):
        cmd = run.w.settings["command"]
        return (
            Plan(tasks=[Task(tool="settle", order_id=cmd["order_id"], amount=cmd["amount"])]),
            {},
            {},
            None,
        )
    try:
        from src.workflows.inference import Inference, supervise_live

        if isinstance(providers[0], Inference) and not run.w.settings.get("intake"):
            if providers[0].settings.version == "v3":
                from src.workflows.hybrid import decide

                return decide(run, state, providers[0])
            # An explicit synthetic capture is an existing deterministic command.
            if re.match(r"^(?:please )?pay ", state["message"], re.I):
                fixed = rules(run, state)
                if fixed and any(t.tool == "pay" for t in fixed.tasks):
                    return fixed, {}, {}, None
            return supervise_live(run, state, providers[0])
        plan = None if force_model else rules(run, state)
        if plan:
            return plan, {}, {}, None
    except ValidationError:
        return Plan(tasks=[Task(tool="escalate")]), {}, {}, "invalid_plan"
    proposed, meta, usage, error = plan_reads(run, state["message"], providers)
    if proposed:
        try:
            allowed = {int(n) for n in ID.findall(state["message"])}
            tasks = [Task(**t.model_dump()) for t in proposed.tasks]
            if any(t.order_id and t.order_id not in allowed for t in tasks):
                raise ValueError()
            return (
                Plan(
                    tasks=tasks,
                    question=ASK
                    if any(t.tool not in GLOBAL and not t.order_id for t in tasks)
                    else None,
                ),
                meta,
                usage,
                None,
            )
        except ValueError:
            error = "invalid_plan"
            if meta.get("calls"):
                meta["calls"][-1].update(error=error, fallback=True)
    return Plan(tasks=[Task(tool="escalate")]), meta, usage, error
