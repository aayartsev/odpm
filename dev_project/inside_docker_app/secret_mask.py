"""Mask known secret values in every log record of the container process.

Installed through ``logging.setLogRecordFactory`` so it survives handler and
formatter changes (Odoo's ``init_logger`` wraps the current factory). Secrets
are registered when they are read, so values read later are masked too. The
Odoo server started by ``execv`` is a new process without this mask.
"""

from __future__ import annotations

import logging
import re
import threading

MASK = "***"
# Shorter values would mask ordinary words in the log.
MIN_SECRET_LENGTH = 4

_PASSWORD_ASSIGNMENT_RE = re.compile(
    r"(password\s*=\s*)('[^']*'|\"[^\"]*\"|[^\s,;)\]}]+)", re.IGNORECASE
)
_FACTORY_MARKER = "_odpm_secret_mask"

_lock = threading.Lock()
_secrets: set[str] = set()


def register_secret(value: str | None) -> None:
    if value and len(value) >= MIN_SECRET_LENGTH:
        with _lock:
            _secrets.add(value)


def clear_secrets() -> None:
    with _lock:
        _secrets.clear()


def mask_text(text: str) -> str:
    with _lock:
        known = sorted(_secrets, key=len, reverse=True)
    for secret in known:
        if secret in text:
            text = text.replace(secret, MASK)
    return _PASSWORD_ASSIGNMENT_RE.sub(rf"\g<1>{MASK}", text)


def _mask_record(record: logging.LogRecord) -> None:
    try:
        message = record.getMessage()
    except Exception:  # noqa: BLE001  # a broken record is logged as is
        return
    masked = mask_text(message)
    if masked != message:
        record.msg = masked
        record.args = None
    if record.exc_info and not record.exc_text:
        exc_text = logging.Formatter().formatException(record.exc_info)
        masked_exc = mask_text(exc_text)
        if masked_exc != exc_text:
            record.exc_text = masked_exc
            record.exc_info = None


def install_log_masking() -> None:
    current = logging.getLogRecordFactory()
    if getattr(current, _FACTORY_MARKER, False):
        return

    def factory(*args, **kwargs) -> logging.LogRecord:
        record = current(*args, **kwargs)
        _mask_record(record)
        return record

    setattr(factory, _FACTORY_MARKER, True)
    logging.setLogRecordFactory(factory)
