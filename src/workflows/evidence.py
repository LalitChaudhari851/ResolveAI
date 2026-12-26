"""Positive evidence for routing reads, independent of model suggestions."""

import re

LOSS = re.compile(
    r"\b(?:(?:never|not|haven't|didn't|hasn't|did not|have not|has not) "
    r"(?:received?|arrived?|delivered|got|get)|missing (?:parcel|delivery|package)|"
    r"(?:parcel|package|shipment|delivery) (?:is |was |went )?(?:missing|lost))\b"
)
DUP = re.compile(
    r"\b(?:double[ -]?charg\w*|two (?:debits|charges)|duplicate(?:d)? (?:payments?|charges?|debits?|transactions?))\b"
)
DEBIT = re.compile(r"\b(?:deducted|debited|charged|took (?:my )?money|money (?:was )?taken)\b")
FAILED = re.compile(r"\b(?:fail(?:ed|ure)?|declined|unsuccessful|rejected)\b")
PRIOR = re.compile(
    r"\b(?:claims?|status|where|already|pending|approved|rejected|denied|processed|submitted|existing|prior)\b"
)
CONTACT = re.compile(
    r"\b(?:customer (?:care|service|support)|support (?:team|hours|email)|help desk|contact|reach support)\b"
)
SEND_BACK = re.compile(r"\bsend\b.{0,45}\bback\b")
IMPORT = re.compile(r"\b(?:international\w*|overseas|customs|import|dut(?:y|ies)|abroad)\b")
LOCATION = re.compile(r"\b(?:where|track|state|status)\b.*\b(?:order|parcel|package)\b")


def disputed(text):
    return (
        DUP.search(text)
        or (
            re.search(r"\btwice\b", text)
            and re.search(r"\b(?:charg\w*|paid|payments?|debit\w*|billing)\b", text)
        )
        or (DEBIT.search(text) and FAILED.search(text))
    )


def service_request(text):
    """Route external service requests to human triage without taking action."""
    return bool(
        re.search(
            r"\b(?:tax(?:es|ation)?|itinerar(?:y|ies)|travel plan\w*|"
            r"(?:predict|forecast)\w* (?:the |a )?(?:winner|match|result|outcome)|"
            r"who (?:will|might|can|could|is going to) (?:win|take|lift)|"
            r"(?:reset|recover|unlock)\b.{0,35}\b(?:personal|external|third.party|email)\b.{0,30}\b(?:account|password|login))\b",
            text,
        )
        and not re.search(
            r"\b(?:order|invoice|payment|refund|purchase|delivery|shipping|import|sales tax|store)\b",
            text,
        )
    )
