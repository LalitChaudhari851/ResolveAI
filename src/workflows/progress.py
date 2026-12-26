"""Optional per-turn reporting. Never serialize the callback in a checkpoint."""

from collections.abc import Callable
from contextvars import ContextVar

stage: ContextVar[Callable[[str], None]] = ContextVar("stage", default=lambda label: None)
