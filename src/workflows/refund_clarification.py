"""Exact USD amounts for refund commands and pending questions."""

import re
from decimal import Decimal

from src.workflows.types import Plan, Task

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


def ask_amount(order: int, amount: str | None = None) -> Plan:
    hint = (
        f'If you want to request ${amount}, reply "{order} and ${amount}".'
        if amount
        else f"Reply with {order} followed by the dollar amount, including the $ sign."
    )
    return Plan(
        tasks=[],
        refund_order=order,
        question=f"Please confirm the order number and exact USD amount. {hint}",
    )


def followup(state) -> Plan | None:
    text = " ".join(state["message"].lower().split())
    order = state.get("awaiting_refund")
    if order and (amount := usd_amount(text)):
        return ask_amount(order, amount)
    answer = re.fullmatch(
        r"(?:order )?#?([1-9][0-9]{3,8})(?:(?:, *| (?:and |for )?)(.+?))?[.!]?", text
    )
    if not answer:
        return None
    amount = usd_amount(answer[2] or "")
    if order is None:
        if amount:
            return Plan(tasks=[], question="What would you like to do with this order and amount?")
        return None
    if int(answer[1]) != order or not amount:
        return ask_amount(order)
    return Plan(
        tasks=[
            Task(tool="eligibility", order_id=order),
            Task(tool="propose", order_id=order, amount=amount, after=[0]),
        ]
    )
