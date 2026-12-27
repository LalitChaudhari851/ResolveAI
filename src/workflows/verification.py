"""Closed, evidence-derived statements are the only allowed customer claims."""

from decimal import Decimal

from src.services.commerce import cancellation_eligible


def statement(r):
    d = r.data
    t = r.task.tool
    if r.status == "failed" and r.category == "timeout":
        return "The service is unavailable. I could not complete the check before it timed out."
    if r.status == "failed" and r.category in {
        "unavailable",
        "invalid_response",
        "discovery_failed",
        "discovery_mismatch",
    }:
        return "The requested service is unavailable. I could not verify the result."
    if r.status == "denied":
        return "That resource is unavailable."
    if r.status == "insufficient":
        return "I could not verify that policy." if t == "policy" else "Human review is needed."
    if r.status == "blocked":
        return "No action was taken for that request."
    if r.status != "ok":
        return f"I could not complete the {t} check."
    if t == "policy":
        if r.telemetry.get("citations") and r.telemetry.get("provider") != "local_faq":
            return d["text"]
        return f"{d['text']} [{r.evidence[0]}]"
    if t == "history":
        return "Recent orders: " + (", ".join(f"{o} ({s})" for o, s in d["orders"]) or "none") + "."
    oid = d["order_id"]
    prefix = f"Order {oid}: "
    if t == "status":
        return prefix + d["status"] + "."
    if t == "track":
        return prefix + d["status"] + ". No carrier ETA is available."
    if t == "investigate":
        return prefix + d["status"] + ". A delivery investigation is needed."
    if t == "details":
        return (
            prefix
            + ", ".join(d["items"])
            + f", {d['date']}, {d['amount']} {d['currency']}, {d['status']}."
        )
    if t == "cancel":
        if d["status"] in {"placed", "shipped"} and d.get("payment") == "paid":
            return (
                prefix + "not eligible for cancellation. Payment captured. "
                "Contact support for help before delivery. No cancellation was performed."
            )
        return (
            prefix
            + (
                "eligible to request cancellation before shipment."
                if cancellation_eligible(d["status"], d.get("payment"))
                else "not eligible for cancellation."
            )
            + " No cancellation was performed."
        )
    if t == "replacement":
        return prefix + "a replacement requires review."
    if t == "payment":
        return prefix + f"payment {d['payment']}, {d['amount']} {d['currency']}."
    if t == "reconcile":
        return (
            prefix
            + f"payment {d['payment']}. "
            + (
                "No successful capture is recorded. Check the payment method before retrying."
                if d["payment"] == "failed"
                else "One payment record is available. A second charge cannot be confirmed from this record."
            )
        )
    if t in {"refund_status", "transactions"}:
        claims = ", ".join(f"#{i} {s} ({a} {d['currency']})" for i, s, a in d["claims"])
        reason = (
            " The rejection reason needs staff review."
            if any(s == "rejected" for _, s, _ in d["claims"])
            else ""
        )
        reviews = ", ".join(d.get("reviews", []))
        return (
            prefix
            + "refunds: "
            + (claims or "none recorded")
            + "."
            + reason
            + (" Review: " + reviews + "." if reviews else "")
        )
    if t in {"eligibility", "return"}:
        answer = (
            f"eligible for a refund up to {d['available']} {d['currency']}."
            if d["eligible"]
            else "not eligible for a refund. " + d["reason"]
        )
        if t == "return":
            if r.telemetry.get("citations") and r.telemetry.get("provider") != "local_faq":
                return answer + " " + d["policy"] + " Return conditions still need confirmation."
            answer += (
                f" {d['policy']} [{r.evidence[-1]}] Return conditions still need confirmation."
            )
        return prefix + answer
    if t == "propose" and d.get("approval_id"):
        if d["level"] == "customer":
            return (
                prefix + f"refund requested for {d['amount']} {d['currency']}. "
                "Please confirm or cancel this refund. No funds moved."
            )
        level = {
            "support": "support review",
            "manager": "manager review",
            "investigate": "manual investigation",
        }[d["level"]]
        return (
            prefix
            + f"refund requested for {d['amount']} {d['currency']}. Waiting for {level}. No funds moved."
        )
    if t == "pay":
        return prefix + "synthetic payment recorded as paid."
    return (
        prefix
        + f"synthetic refund #{d['refund_id']} {d['status']} for {d['amount']} {d['currency']}."
    )


def verify(tasks, results, candidate=None):
    if len(tasks) != len(results):
        raise ValueError("missing task")
    answers = []
    for index, (t, r) in enumerate(zip(tasks, results, strict=True)):
        if r.task != t or r.index != index:
            raise ValueError("wrong task")
        if r.status == "ok":
            if not r.evidence:
                raise ValueError("missing evidence")
            if t.order_id and r.data.get("order_id") != t.order_id:
                raise ValueError("wrong order")
            if t.tool in {"propose", "settle", "pay"}:
                if t.tool != "pay":
                    if (
                        not (
                            r.data.get("refund_id")
                            or (t.tool == "propose" and r.data.get("approval_id"))
                        )
                        or Decimal(r.data["amount"]) <= 0
                    ):
                        raise ValueError("invalid receipt")
                    if t.amount and Decimal(t.amount) != Decimal(r.data["amount"]):
                        raise ValueError("amount mismatch")
                expected = {"pay": "paid", "propose": "requested", "settle": "completed"}[t.tool]
                if r.data.get("status") != expected or not r.data.get("success"):
                    raise ValueError("unverified success")
        answers.append(statement(r))
    text = " ".join(answers)
    if candidate is not None and candidate != text:
        raise ValueError("unsupported claim")
    return text


def render(results, evidence_ids):
    """Only ordering is variable. Require the complete verified evidence once."""
    blocks = {f"E{i + 1}": statement(result) for i, result in enumerate(results)}
    if len(evidence_ids) != len(blocks) or set(evidence_ids) != blocks.keys():
        raise ValueError("missing or unexpected evidence")
    return " ".join(blocks[key] for key in evidence_ids)
