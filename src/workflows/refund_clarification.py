"""Exact USD amounts for refund commands and pending questions."""

import re
from decimal import Decimal

from src.workflows.types import Plan, RefundDraft, Task

_SMALL = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
_TENS = "twenty thirty forty fifty sixty seventy eighty ninety".split()
_WORDS = {name: n for n, name in enumerate(_SMALL)}
for _n, _name in enumerate(_TENS, 2):
    _WORDS[_name] = 10 * _n
    for _i in range(1, 10):
        _WORDS[f"{_name} {_SMALL[_i]}"] = 10 * _n + _i


def usd_amount(text: str) -> str | None:
    """Require a currency marker so a second order ID cannot become a price."""
    numeric = re.fullmatch(
        r"(?:\$ *|usd )([0-9]{1,12}(?:\.[0-9]{1,2})?)"
        r"|([0-9]{1,12}(?:\.[0-9]{1,2})?) (?:usd|dollars?)",
        text,
    )
    if numeric:
        amount = Decimal(numeric[1] or numeric[2])
    else:
        words = re.fullmatch(r"([a-z]+(?:[ -][a-z]+)?) dollars?", text)
        if not words:
            return None
        amount = Decimal(_WORDS.get(words[1].replace("-", " "), 0))
    return f"{amount:.2f}" if amount > 0 else None


def normalize_refund(text: str) -> str:
    """Translate one explicit amount into the existing dollar-first command.

    Keep all other text intact for the planner's ambiguity and safety checks.
    In particular, never extract a price from a condition or a second amount.
    """
    match = re.fullmatch(
        r"(?P<command>(?:please )?(?:(?:request|start|submit|issue) )?"
        r"(?:a |my )?(?:partial )?refund) "
        r"(?:(?:for )?(?:order )?#?(?P<order>[1-9][0-9]{3,8}) for (?P<price>[^!?]{1,64}?)"
        r"|(?:of )?(?P<words>[a-z]+(?:[ -][a-z]+)? dollars?) (?:for|on) "
        r"(?:order )?#?(?P<target>[1-9][0-9]{3,8}))[.!]?",
        text,
    )
    if match and (amount := usd_amount(match["price"] or match["words"])):
        order = match["order"] or match["target"]
        return f"{match['command']} ${amount} for order {order}"
    return text


def draft(order: int | None, amount: str | None, question: str | None = None) -> Plan:
    if question is None:
        if order and amount:
            question = f'Prepare a ${amount} refund request for order {order}? Reply "prepare" or "cancel".'
        elif order:
            question = f"What exact USD amount should I request for order {order}?"
        elif amount:
            question = f"Which order number should I use for the ${amount} refund?"
        else:
            question = "Which order number and exact USD amount should I use for the refund?"
    return Plan(
        tasks=[],
        refund_draft=RefundDraft(refund_order=order, refund_amount=amount),
        question=question,
    )


def reason_category(message: str):
    if re.search(r"fraud|dispute|duplicate|twice|suspicious|unauthori[sz]ed", message, re.I):
        return "dispute"
    if re.search(r"damage|broken|defect", message, re.I):
        return "damage"
    return None


def propose(order: int, amount: str | None) -> Plan:
    return Plan(
        tasks=[
            Task(tool="eligibility", order_id=order),
            Task(tool="propose", order_id=order, amount=amount, after=[0]),
        ]
    )


def dollars(text: str) -> str | None:
    # Bare short numbers are amounts only in an explicit USD context. A four-digit
    # number may be an order, so always require a currency marker for those.
    if re.fullmatch(r"[0-9]{1,3}(?:\.[0-9]{1,2})?", text) or text.replace("-", " ") in _WORDS:
        return usd_amount(text + " dollars")
    return usd_amount(text)


def clean(text):
    return re.sub(r"[.!]$", "", " ".join(text.lower().split()))


ORDER = r"(?:order )?#?([1-9][0-9]{3,8})"
EDIT = re.compile(
    r"(?:actually,? )?(?:make (?:it|that)|change (?:it|that|the amount|the order) to|use|i meant) (.+?)(?: instead)?"
)
STOP = re.compile(
    r"(?:no|no,? thanks|no,? thank you|no,? (?:please cancel|cancel it)|never mind|nevermind|(?:please )?cancel(?: it| (?:this|the) refund)?(?: please)?)"
)


def correction(text: str) -> tuple[int | None, str | None] | None:
    match = EDIT.fullmatch(text)
    if not match:
        return None
    value = match[1]
    if order := re.fullmatch(ORDER, value):
        if value.startswith(("order ", "#")) or "the order to" in text:
            return int(order[1]), None
        return None
    if "the order to" not in text and (amount := dollars(value)):
        return None, amount
    return None


def _detail(text, detail):
    """A fragment is not a refund request. Wait for an explicit operation."""
    order, amount = detail.get("order"), detail.get("amount")
    if text in {"refund", "request a refund", "i want a refund", "i need a refund", "refund it"}:
        return draft(order, amount)
    if amount and (match := re.fullmatch(r"refund (?:for )?" + ORDER, text)):
        if order and order != int(match[1]):
            return draft(None, amount)
        return propose(int(match[1]), amount)
    if order:
        for tool, pattern in (
            ("status", r"(?:order |delivery )?status|where is it\??"),
            ("track", r"track(?: it)?|tracking"),
            ("payment", r"payment(?: status)?"),
            ("eligibility", r"refund eligibility"),
        ):
            if re.fullmatch(pattern, text):
                return Plan(tasks=[Task(tool=tool, order_id=order)])
        if match := re.fullmatch(r"refund (?:of )?(.+)", text):
            if value := usd_amount(match[1]):
                return propose(order, value)
    return None


def followup(state) -> Plan | None:
    plan = _followup(state)
    prior = state.get("awaiting_refund") or {}
    if plan and plan.refund_draft and prior.get("reason"):
        plan.refund_draft.reason = prior["reason"]
    return plan


def _followup(state) -> Plan | None:
    text = clean(state["message"])
    saved = state.get("awaiting_refund")
    order = saved.get("refund_order") if saved else None
    amount = saved.get("refund_amount") if saved else None
    if revision := state.get("revision"):
        return propose(revision["order"], revision["amount"])
    if detail := state.get("awaiting_detail"):
        if plan := _detail(text, detail):
            return plan
    if not saved and not state.get("awaiting"):
        if match := re.fullmatch(ORDER, text):
            oid = int(match[1])
            return Plan(
                tasks=[],
                loose_detail={"order": oid},
                question=f"What would you like to do with order {oid}? You can check its status, payment or refund eligibility.",
            )
        if value := dollars(text):
            return Plan(
                tasks=[],
                loose_detail={"amount": value},
                question=f"What would you like to do with ${value}? No refund was requested.",
            )
    if saved and text in {
        "full",
        "full amount",
        "full refund",
        "the full amount",
        "full please",
        "full refund please",
        "all of it",
    }:
        if order:
            return propose(order, None)
        return draft(
            None, None, "Which order should I use? I need one order before preparing a full refund."
        )
    if saved and text in {"partial", "partial refund", "partial please", "a partial refund"}:
        return draft(order, None)
    if saved and STOP.fullmatch(text):
        return Plan(tasks=[], question="Refund draft cancelled. No refund was requested.")
    if STOP.fullmatch(text) or text in {"yes", "yes please", "go ahead"}:
        return Plan(
            tasks=[], question="No action taken. Use the latest refund prompt to confirm or cancel."
        )
    if EDIT.fullmatch(text):
        if not saved:
            return Plan(
                tasks=[],
                question="Which refund should I change? Check the latest request before proceeding.",
            )
        if edit := correction(text):
            order, amount = edit[0] or order, edit[1] or amount
            if order and amount and state.get("reply_bound"):
                return propose(order, amount)
            return draft(order, amount)
        return draft(
            order,
            amount,
            "Please give one exact USD amount or one order number. No change was made.",
        )
    if saved and text == "prepare" and order and amount:
        return propose(order, amount)
    # Keep the unambiguous half of an either/or question. Don't pick the
    # first candidate, even when it happens to be a previously checked order.
    alternatives = re.fullmatch(
        r"(?:(?:please )?refund (?:(.+?) for )?)?" + ORDER + r" (?:or|and) " + ORDER + r"\??", text
    )
    if alternatives and (saved or "refund" in text):
        return draft(None, usd_amount(alternatives[1]) if alternatives[1] else amount)
    if " or " in text and (saved or text.startswith("refund ")):
        choices = re.fullmatch(r"refund (.+) for " + ORDER + r"\??", text)
        prefix = re.fullmatch(r"refund " + ORDER + r" for .+", text)
        if choices and all(usd_amount(part) for part in choices[1].split(" or ")):
            return draft(int(choices[2]), None)
        if prefix:
            return draft(int(prefix[1]), None)
        return draft(order if saved else None, None)
    if saved and amount and text in {"it", "that order", "my other order", "the other order"}:
        ref = state.get("other_order") if "other" in text else state.get("last_order")
        return propose(ref, amount) if ref else draft(None, amount)
    if saved and (value := dollars(text)):
        if order and state.get("reply_bound"):
            return propose(order, value)
        return draft(order, value)
    reply = text
    if saved and amount and re.fullmatch(r"refund (?:for )?" + ORDER, text):
        reply = re.sub(r"^refund (?:for )?", "", text)
    answer = re.fullmatch(ORDER + r"(?:(?:, *| (?:and |for )?)(.+?))?", reply)
    if answer:
        value = usd_amount(answer[2] or "")
        if not saved:
            if value:
                return Plan(
                    tasks=[],
                    loose_detail={"order": int(answer[1]), "amount": value},
                    question="What would you like to do with this order and amount?",
                )
            return None
        supplied = int(answer[1])
        if order and supplied != order:
            # A changed order does not invalidate a single exact amount.
            # Conflicting amounts, conditions and unsupported units are never carried.
            keep = value if answer[2] else amount
            if amount and value and amount != value:
                keep = None
            hint = f" for the ${keep} refund" if keep else ""
            choice = draft(
                None,
                keep,
                f"You mentioned orders {order} and {supplied}. Which order should I use{hint}?",
            )
            choice.refund_draft.choosing_order = True
            return choice
        if answer[2] and not value:
            return draft(supplied, None)
        if value or amount:
            if saved.get("choosing_order") and not value and not state.get("reply_bound"):
                return draft(supplied, amount)
            return propose(supplied, value or amount)
        return draft(supplied, None)

    other = state.get("other_order")
    if re.fullmatch(
        r"(?:(?:what about|where is|show|check|track) )?(?:my |the )?other order\??", text
    ):
        tool = "track" if text.startswith("track") else "status"
        return Plan(
            tasks=[Task(tool=tool, order_id=other)],
            question=None if other else "Which order number should I use?",
        )
    if match := re.fullmatch(
        r"(?:please )?refund (it|that order|my other order|the other order)(?: for (.+))?", text
    ):
        ref = other if "other" in match[1] else (order if saved else state.get("last_order"))
        value = usd_amount(match[2] or "") if match[2] else amount
        return propose(ref, value) if ref and value else draft(ref, value)
    if match := re.fullmatch(
        r"(?:please )?(?:request |start |i want |i need )?(?:a )?(?:partial )?refund (?:of )?(.+?)(?: (?:for|on) (it|that order|my other order))?",
        text,
    ):
        if value := usd_amount(match[1]):
            ref = order if saved else state.get("single_order")
            if match[2]:
                ref = other if "other" in match[2] else (order or state.get("last_order"))
            return propose(ref, value) if ref else draft(None, value)
    if match := re.fullmatch(
        r"(?:i want|i need|i'd like|can i get) (?:a |my )?(?:partial )?refund(?: (?:for|on) "
        + ORDER
        + r")?\??",
        text,
    ):
        return draft(int(match[1]) if match[1] else order or state.get("single_order"), amount)
    if text in {"refund", "partial refund", "request a refund", "request a partial refund"}:
        return draft(order or state.get("single_order"), amount)
    if (
        saved
        and "refund" not in text
        and re.search(r"\b(?:dollars?|usd|euros?)\b|\$|^\d|^order |^yes\b", text)
    ):
        return draft(order, None, "Please give one exact USD amount. No refund was requested.")
    return None
