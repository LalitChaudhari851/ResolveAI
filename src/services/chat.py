"""Share sanitized turn handling between the two local entry points."""

import re


def safe_text(value: str) -> str:
    value = re.sub(
        r"(?i)(?:eyJ[\w-]+\.[\w-]+\.[\w-]+|ra_[\w-]{40,}|[a-z0-9_-]{43,})", "[redacted]", value
    )
    # A labelled passphrase may include spaces. Never retain the remainder of that line.
    value = re.sub(
        r"(?im)\b(?:password|passphrase|secret|signing[_ -]?key|jwt[_ -]?secret)(?:\s*[:=]\s*|\s+).*$",
        "[redacted]",
        value,
    )
    value = re.sub(
        r"(?i)(?:bearer\s+|(?:api[_-]?key|token|password)\s*[:=]\s*|(?:postgres(?:ql)?(?:\+psycopg)?|https?)://)\S+",
        "[redacted]",
        value,
    )
    value = re.sub(r"(?i)\b(?:sk-|gsk_|AIza)[A-Za-z0-9_-]{12,}", "[redacted]", value)
    value = re.sub(
        r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}",
        lambda m: m[0] if m[0] == "support@example.com" else "[email]",
        value,
    )
    value = re.sub(r"(?i)\b(?:cvv|cvc|pin|otp)\s*[:=]?\s*\d+", "[redacted]", value)
    value = re.sub(r"(?<!\d)(?:\d[ -]?){10,12}(?!\d)", "[phone]", value)
    return re.sub(r"(?<!\d)(?:\d[ -]?){13,19}(?!\d)", "[number]", value)


def safe_reply(value: str) -> str:
    """Preserve only exact, pinned public guidance in assistant output."""
    if "password" in value.lower() and "[" in value:
        from src.knowledge.service import catalog

        for doc in catalog().values():
            if doc.current and doc.access == "public" and doc.tenant == 0:
                passage = f"{doc.text} [{doc.title}, {doc.section} | {doc.id}]"
                before, match, after = value.partition(passage)
                if match:
                    return safe_text(before) + match + safe_text(after)
    return safe_text(value)


def public_trace(entries):
    trace = []
    for call in entries:
        args = call.get("args") or {}
        result = call.get("result")
        safe_result = None
        if isinstance(result, dict):
            safe_result = {
                k: v
                for k, v in result.items()
                if k in {"order_id", "eligible", "success", "status", "escalated"}
            }
        trace.append(
            dict(
                agent=call["agent"],
                tool=call["tool"],
                args={"order_id": args["order_id"]}
                if isinstance(args.get("order_id"), int)
                else {},
                result=safe_result,
            )
        )
    return trace
