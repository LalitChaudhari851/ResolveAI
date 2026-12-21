import json
import logging
import sys
from contextvars import ContextVar
from datetime import UTC, datetime

request_context = ContextVar("request_context", default={})


class JsonFormatter(logging.Formatter):
    def format(self, record):
        fields = getattr(record, "extra_fields", {})
        return json.dumps(
            {
                "timestamp": datetime.now(UTC).isoformat(),
                "level": record.levelname,
                "logger": record.name,
                "event": record.getMessage(),
                **request_context.get(),
                **fields,
            }
        )


def configure_logging(level=logging.INFO):
    root = logging.getLogger("support_agent")
    if root.handlers:
        return
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    root.addHandler(handler)
    root.setLevel(level)
    root.propagate = False
