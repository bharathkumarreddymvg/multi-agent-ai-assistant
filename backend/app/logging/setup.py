import json
import logging
import re
import sys
from contextvars import ContextVar

request_id_var: ContextVar[str] = ContextVar("request_id", default="-")
trace_id_var: ContextVar[str] = ContextVar("trace_id", default="-")

_REDACT = [
    (re.compile(r"(?i)(api[_-]?key|authorization|password|secret|token)(\"?\s*[:=]\s*\"?)([^\s\",}]+)"), r"\1\2[REDACTED]"),
    (re.compile(r"eyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{5,}"), "[REDACTED_JWT]"),
    (re.compile(r"AIza[0-9A-Za-z_\-]{30,}"), "[REDACTED_KEY]"),
]


def redact(text: str) -> str:
    for pat, rep in _REDACT:
        text = pat.sub(rep, text)
    return text


class JsonFormatter(logging.Formatter):
    def format(self, record):
        d = {"ts": self.formatTime(record), "level": record.levelname, "logger": record.name,
             "msg": redact(record.getMessage()), "request_id": request_id_var.get(), "trace_id": trace_id_var.get()}
        if record.exc_info:
            d["stack"] = redact(self.formatException(record.exc_info))
        return json.dumps(d)


def setup_logging(level: int = logging.INFO):
    h = logging.StreamHandler(sys.stdout)  # stdout only: no persistent local log files
    h.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers = [h]
    root.setLevel(level)
    logging.getLogger("httpx").setLevel(logging.WARNING)
