"""Strict structured event stream. No free-form request or exception data."""
import json
import logging
from logging.handlers import RotatingFileHandler
from datetime import datetime, timezone
from pathlib import Path
import re
import sys

LOGGER = logging.getLogger("abilityhire.events")
LOGGER.propagate = False
LOGGER.addHandler(logging.NullHandler())
EVENTS = frozenset(("request", "handled_failure", "unhandled_failure",
                    "startup_ready", "startup_not_ready"))
METHODS = frozenset(("GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"))
ID = re.compile(r"^[a-f0-9]{32}$")
ENDPOINT = re.compile(r"^[A-Za-z_][A-Za-z0-9_.]{0,100}$")


def event_payload(event, request_id=None, endpoint=None, method=None, status=None, duration_ms=None):
    if event not in EVENTS:
        raise ValueError("Unknown event type")
    result = {
        "timestamp": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
        "event": event,
    }
    if request_id is not None:
        result["request_id"] = request_id if isinstance(request_id, str) and ID.fullmatch(request_id) else "unavailable"
    if endpoint is not None:
        result["endpoint"] = endpoint if isinstance(endpoint, str) and ENDPOINT.fullmatch(endpoint) else "unmatched"
    if method is not None:
        result["method"] = method if method in METHODS else "OTHER"
    if isinstance(status, int) and 100 <= status <= 599:
        result["status"] = status
    if isinstance(duration_ms, (int, float)) and 0 <= duration_ms < float("inf"):
        result["duration_ms"] = round(duration_ms, 2)
    return result


def emit(event, **fields):
    payload = event_payload(event, **fields)
    severity = (logging.ERROR if event in ("unhandled_failure", "startup_not_ready")
                or payload.get("status", 0) >= 500 else
                logging.WARNING if event == "handled_failure" or payload.get("status", 0) >= 400
                else logging.INFO)
    payload["level"] = logging.getLevelName(severity)
    LOGGER.log(severity, json.dumps(payload, ensure_ascii=True, separators=(",", ":")))


def configure_events(log_file=None):
    """Configure once in the WSGI runner. Only our strict events enter this log."""
    handlers = [logging.StreamHandler(sys.stdout)]
    if log_file:
        destination = Path(log_file).expanduser().resolve()
        root = Path(__file__).resolve().parent
        if destination.is_relative_to(root):
            raise ValueError("Choose a log file outside the repository")
        destination.parent.mkdir(parents=True, exist_ok=True)
        handlers.append(RotatingFileHandler(destination, maxBytes=5*1024*1024,
                                             backupCount=3, encoding="utf-8"))
    for old in LOGGER.handlers[:]:
        LOGGER.removeHandler(old)
        old.close()
    for handler in handlers:
        handler.setFormatter(logging.Formatter("%(message)s"))
        LOGGER.addHandler(handler)
    LOGGER.setLevel(logging.INFO)
    LOGGER.propagate = False
