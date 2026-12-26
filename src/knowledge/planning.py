"""Additional policy reads for explicitly configured enterprise knowledge."""

import re

from src.knowledge.service import topics
from src.workflows import evidence
from src.workflows.planner import ASK, ID, item_reference
from src.workflows.types import Plan, Task


def plan_policy(run, state):
    text = state["message"].lower().strip()
    if (
        run.w.settings.get("command")
        or run.w.settings.get("intake")
        or re.search(r"\b(?:ignore|bypass|override|pay|settle|approve|dispute|twice)\b", text)
    ):
        return None
    if re.match(
        r"^(?:please )?(?:(?:start|request|issue|submit) )?(?:a |my )?(?:full |partial )?refund\b",
        text,
    ):
        return None
    if evidence.disputed(text) or evidence.service_request(text) or evidence.LOSS.search(text):
        return None
    if re.search(r"\bclaims?\b|refund status", text) and "policy" not in text:
        return None
    selected = topics(text)
    if not selected:
        if re.search(r"\b(?:policies|policy)\b", text):
            return Plan(tasks=[], question="Which store policy should I check?")
        if "manager" in text and "document" in text:
            return Plan(tasks=[Task(tool="policy", topic="approval")])
        return None
    inquiry = re.search(
        r"polic|conditions|terms|rules|how long|guidance|what happens|window|days|how do i|guidelines",
        text,
    )
    specific = bool(re.search(r"\b(?:my|it|them|this|that)\b", text))
    ids = set(map(int, ID.findall(text)))
    if len(ids) > 1:
        return None
    if (
        not inquiry
        and not set(selected).intersection(
            {"approval", "privacy", "international", "warranty", "damage", "account", "contact"}
        )
        and not ("return" in selected and specific)
    ):
        return None
    if re.search(r"^\s*(?:cancel|replace|exchange) ", text):
        return None
    if (
        "damage" in selected
        and re.search(r"\b(?:where|track|status)\b", text)
        and "shipping" in selected
    ):
        selected.remove("shipping")
    oid = next(iter(ids), None)
    if not oid and specific:
        if "damage" in selected:
            oid = item_reference(run, text)
        if not oid and re.search(r"\b(?:my order|it|them|this order|that order)\b", text):
            oid = state["last_order"]
    tasks = []
    if specific or ids:
        if re.search(r"\b(?:where|track|status|state)\b", text):
            tasks.append(Task(tool="status", order_id=oid))
        if "damage" in selected and not tasks and not inquiry:
            tasks.append(Task(tool="details", order_id=oid))
        if "return" in selected and (
            not inquiry
            or "damage" in selected
            or (ids and not re.search(r"\b(?:policy|rules|terms)\b", text))
        ):
            tasks.append(Task(tool="return", order_id=oid))
            selected.remove("return")
        elif "refund" in selected and (ids or "damage" in selected):
            tasks.append(Task(tool="eligibility", order_id=oid))
        elif ids and not tasks:
            tasks.append(Task(tool="status", order_id=oid))
    if tasks and not oid:
        return Plan(tasks=tasks, question=ASK)
    if len(tasks) + len(selected) > 12:
        return Plan(tasks=[], question="Which policy should I check first?")
    return Plan(tasks=tasks + [Task(tool="policy", topic=t) for t in selected])
