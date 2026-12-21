"""Server-configured routing and process-local admission control. No network probes."""

import os
import threading
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Protocol

CAPABILITIES = frozenset({"schema", "json", "tools"})
TRANSIENT = {"timeout", "provider_failure", "unavailable", "rate_limit"}


class Target(Protocol):
    provider: str
    model: str
    structured: str
    port: int


@dataclass(frozen=True)
class Route:
    target: Target
    capabilities: frozenset[str] = CAPABILITIES

    @property
    def key(self):
        t = self.target
        return t.provider, t.model, t.port


def capabilities(name):
    raw = os.getenv(name)
    if raw is None:
        return CAPABILITIES
    options = frozenset(raw.split(","))
    if not options <= CAPABILITIES:
        raise ValueError("Invalid structured capability")
    return options


def retry_after(header):
    if not header:
        return 0
    try:
        if header.isdigit():
            seconds = int(header)
        else:
            seconds = (parsedate_to_datetime(header) - datetime.now(UTC)).total_seconds()
        return min(86400, max(0, seconds))
    except (ValueError, TypeError, OverflowError):
        return 0


@dataclass
class State:
    failures: int = 0
    until: float = 0
    probing: bool = False


class Circuits:
    """Only one half-open probe may run after a cooldown."""

    def __init__(self, threshold=3, cooldown=30, clock=time.monotonic):
        self.threshold = threshold
        self.cooldown = cooldown
        self.clock = clock
        self.states = {}
        self.lock = threading.Lock()

    def admit(self, key):
        with self.lock:
            state = self.states.setdefault(key, State())
            if state.probing or self.clock() < state.until:
                return False
            if state.failures >= self.threshold or state.until:
                state.probing = True
            return True

    def record(self, key, error, delay=0):
        with self.lock:
            state = self.states.setdefault(key, State())
            if error in TRANSIENT:
                state.failures += 1
                if delay or state.probing or state.failures >= self.threshold:
                    state.until = max(state.until, self.clock() + (delay or self.cooldown))
            elif state.probing or self.clock() >= state.until:
                state.failures = 0
                state.until = 0
            state.probing = False
            return "open" if state.until > self.clock() else "degraded" if error else "healthy"


shared = Circuits()


class Gateway:
    def __init__(self, primary, alternate=None, circuits=None, complex_routing=False):
        self.complex_routing = complex_routing
        self.primary = primary
        self.alternate = alternate
        self.circuits = circuits or shared

    def select(self, stage, payload, remaining, previous=None):
        if remaining <= 0:
            return None, "deadline"
        if self.primary.target.provider == "offline":
            # Offline adapters (including injected failures) never admit a live alternate.
            return self.primary, "offline"
        complex_task = (
            len(payload.get("blocks", [])) > 1
            if stage == "answer"
            else len(payload) > 1
            if "s0" in payload
            else len(payload.get("message", "")) >= 240
        )
        routes = [self.primary]
        if self.alternate:
            routes.append(self.alternate)
            if previous == self.primary.key or (
                self.complex_routing and not previous and complex_task and remaining >= 5
            ):
                routes.reverse()
        reason = "unsupported_capability"
        for route in routes:
            if self.primary.target.structured not in route.capabilities:
                continue
            if not self.circuits.admit(route.key):
                reason = "circuit_open"
                continue
            return route, (
                "retry"
                if previous
                else "complex"
                if complex_task and remaining >= 5
                else "standard"
            ) if route == routes[0] else reason
        return None, reason
