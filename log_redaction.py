"""Keep secrets carried in URL query strings out of server logs (#550).

Browsers cannot set headers on an EventSource or a WebSocket, so some routes take the session token in the URL, and every
server that writes an access log then writes the token too. This replaces the value and keeps the rest of the line.

It covers only logs written by these Python processes. A proxy in front of them keeps its own.
"""
import logging
import re
import sys
from urllib.parse import unquote_plus

REDACTED = "REDACTED"

# Loggers that receive request lines: the Werkzeug development server, and uvicorn (HTTP, and WebSocket accepts on "error").
REQUEST_LOGGERS = ("werkzeug", "uvicorn.access", "uvicorn.error")

_PARAM = re.compile(r"""([?&;])([^=&;?#\s"'\x1b]+)=([^&#\s"'\x1b]+)""")
_SECRET_NAME = re.compile(r"token|secret|passw|api[_-]?key|admin[_-]?key|jwt|^key$|^authorization$", re.IGNORECASE)


def _mask(match):
    separator, name, value = match.groups()
    # The server decodes the name before reading it, so `t%6Fken=` is a token too.
    return f"{separator}{name}={REDACTED if _SECRET_NAME.search(unquote_plus(name)) else value}"


def redact(text):
    return _PARAM.sub(_mask, text)


class RedactQueryFilter(logging.Filter):
    """Rewrites a record in place. Arguments are redacted one by one because uvicorn's access formatter reads them."""

    def filter(self, record):
        # The format string is never rewritten on its own: masking `token=%s` would eat the placeholder.
        if isinstance(record.args, tuple):
            record.args = tuple(redact(a) if isinstance(a, str) else a for a in record.args)
        try:
            message = record.getMessage()
        except Exception:
            return True   # a malformed record; logging reports that itself
        if redact(message) != message:   # the secret is in the format string, or split between it and an argument
            record.msg, record.args = redact(message), ()
        return True


_FILTER = RedactQueryFilter()


def install():
    """Attach the filter to the request loggers. Safe to call more than once."""
    for name in REQUEST_LOGGERS:
        logging.getLogger(name).addFilter(_FILTER)


class RedactingStream:
    """For servers that write request lines to a stream and not through `logging` (eventlet's `log=`)."""

    def __init__(self, stream=None):
        self._stream = stream

    def write(self, text):
        return (self._stream or sys.stderr).write(redact(text))

    def flush(self):
        (self._stream or sys.stderr).flush()
