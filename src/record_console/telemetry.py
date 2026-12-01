"""Structured logging with secret redaction, plus systemd notify/watchdog.

Rules: no API keys, tokens or passwords ever reach a log line, and tag UIDs are
partially masked. Structured fields go in ``extra={"fields": {...}}``.
"""

from __future__ import annotations

import json
import logging
import os
import re
import socket
import sys
import time
from typing import Any

from .config import LogFormat, LoggingConfig
from .models import redact_uid

_SECRET_KEY = re.compile(r"(key|token|secret|password|passwd|authorization|cookie)", re.I)
# Long unbroken alphanumeric runs look like credentials (e.g. a pasted API key).
# Hyphenated file names don't match, so media paths stay readable.
_SECRET_VALUE = re.compile(r"\b[A-Za-z0-9]{32,}\b")


def sanitize_fields(fields: dict[str, Any]) -> dict[str, Any]:
    clean: dict[str, Any] = {}
    for key, value in fields.items():
        if _SECRET_KEY.search(key):
            clean[key] = "***"
        elif key in ("uid", "tag_uid") and isinstance(value, str):
            clean[key] = redact_uid(value)
        else:
            clean[key] = value
    return clean


def scrub(text: str) -> str:
    """Mask anything that looks like a long opaque credential in free text."""
    return _SECRET_VALUE.sub(lambda m: m.group(0)[:4] + "…", text)


class RedactingFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        fields = getattr(record, "fields", None)
        if isinstance(fields, dict):
            record.fields = sanitize_fields(fields)
        return True


class TextFormatter(logging.Formatter):
    def __init__(self, *, timestamps: bool):
        super().__init__()
        self._timestamps = timestamps

    def format(self, record: logging.LogRecord) -> str:
        message = scrub(record.getMessage())
        fields = getattr(record, "fields", None) or {}
        tail = "".join(f" {k}={v}" for k, v in fields.items())
        prefix = ""
        if self._timestamps:
            prefix = time.strftime("%H:%M:%S", time.localtime(record.created)) + f".{int(record.msecs):03d} "
        line = f"{prefix}{record.levelname:<7} {record.name.removeprefix('record_console.'):<12} {message}{tail}"
        if record.exc_info:
            line += "\n" + scrub(self.formatException(record.exc_info))
        return line


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": round(record.created, 3),
            "level": record.levelname.lower(),
            "logger": record.name,
            "msg": scrub(record.getMessage()),
        }
        payload.update(getattr(record, "fields", None) or {})
        if record.exc_info:
            payload["exc"] = scrub(self.formatException(record.exc_info))
        return json.dumps(payload, ensure_ascii=False, default=str)


def setup_logging(cfg: LoggingConfig, *, level_override: str | None = None, stream=None) -> None:
    root = logging.getLogger()
    for handler in list(root.handlers):
        root.removeHandler(handler)
    handler = logging.StreamHandler(stream or sys.stderr)
    # journald stamps every line itself; avoid double timestamps under systemd.
    under_journald = "JOURNAL_STREAM" in os.environ
    if cfg.format is LogFormat.JSON:
        handler.setFormatter(JsonFormatter())
    else:
        handler.setFormatter(TextFormatter(timestamps=not under_journald))
    handler.addFilter(RedactingFilter())
    root.addHandler(handler)
    root.setLevel((level_override or cfg.level).upper())


# --------------------------------------------------------------------------- systemd


def sd_notify(message: str) -> bool:
    """Send a datagram to systemd's notify socket (Type=notify, watchdog)."""
    address = os.environ.get("NOTIFY_SOCKET")
    if not address:
        return False
    if address.startswith("@"):
        address = "\0" + address[1:]
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as sock:
            sock.connect(address)
            sock.sendall(message.encode("utf-8"))
        return True
    except OSError:
        return False


class Watchdog:
    """Pings systemd at half the configured ``WatchdogSec`` from the event loop, so a
    wedged loop gets the service restarted."""

    def __init__(self) -> None:
        usec = os.environ.get("WATCHDOG_USEC")
        self.interval_s = int(usec) / 2_000_000 if usec and usec.isdigit() else None
        self._last = 0.0

    def ping(self) -> None:
        if self.interval_s is None:
            return
        now = time.monotonic()
        if now - self._last >= self.interval_s:
            sd_notify("WATCHDOG=1")
            self._last = now
