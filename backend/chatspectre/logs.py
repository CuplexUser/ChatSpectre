"""Keeps the YouTube API key out of log output, wherever that goes: the console, a file, or the launcher's window."""

from __future__ import annotations

import logging

from .config import settings

MASK = "***"


class MaskingFormatter(logging.Formatter):
    """Masks secrets in what another formatter produces: the message, its arguments and any traceback."""

    def __init__(self, inner: logging.Formatter, secret: str) -> None:
        super().__init__()
        self.inner = inner
        self.secret = secret

    def format(self, record: logging.LogRecord) -> str:
        return self.inner.format(record).replace(self.secret, MASK)


def mask_secrets(secret: str | None = None) -> None:
    """Mask the API key in every log handler set up so far. Call it once logging is configured."""
    secret = settings.youtube_api_key if secret is None else secret
    if not secret:
        return
    loggers = [logging.getLogger(), *(x for x in logging.Logger.manager.loggerDict.values() if isinstance(x, logging.Logger))]
    for handler in {h for logger in loggers for h in logger.handlers}:
        if not isinstance(handler.formatter, MaskingFormatter):
            handler.setFormatter(MaskingFormatter(handler.formatter or logging.Formatter(), secret))
