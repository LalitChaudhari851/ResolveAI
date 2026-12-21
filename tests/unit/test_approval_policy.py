from decimal import Decimal

import pytest

from src.services.approval_policy import Actor, Forbidden, Policy, ReviewRequired


@pytest.mark.parametrize(
    "amount,level",
    [
        ("0.01", "customer"),
        ("24.99", "customer"),
        ("25", "support"),
        ("100", "support"),
        ("100.01", "manager"),
    ],
)
def test_thresholds(amount, level):
    assert Policy.load().classify(Decimal(amount), "USD")[0] == level


def test_risk_overrides_value():
    assert Policy.load().classify(Decimal("1"), "USD", True) == ("investigate", "flagged")


def test_currency_fails_closed():
    with pytest.raises(ReviewRequired):
        Policy.load().classify(Decimal(1), "EUR")


@pytest.mark.parametrize(
    "setting,value",
    [
        ("CONFIRM_BELOW", ""),
        ("SUPPORT_THROUGH", "24"),
        ("CONFIRM_BELOW", "1.001"),
        ("SUPPORT_THROUGH", "Infinity"),
        ("APPROVAL_SECONDS", "0"),
    ],
)
def test_invalid_policy(monkeypatch, setting, value):
    monkeypatch.setenv("RESOLVE_" + setting, value)
    with pytest.raises(ReviewRequired):
        Policy.load()


def test_actor_requires_exact_scope():
    with pytest.raises(Forbidden):
        Actor(1, "customer").scope()
    with pytest.raises(Forbidden):
        Actor(1, "manager", 1).scope()
    with pytest.raises(Forbidden):
        Actor(1, "unknown").scope()
