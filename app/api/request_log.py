"""Production logs: one JSON line per record, each tied to the request that caused it.

Logs must never hold passwords, constraint reasons or other personal details, so:
- a request is logged by method, path, status and time, without query, body, cookies or
  address;
- an exception is logged by its type and the lines of code it passed through, never by its
  message, because database errors quote the values that were being saved.
"""

import json
import logging
import secrets
import sys
import time
import traceback
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any

from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

request_id: ContextVar[str | None] = ContextVar("request_id", default=None)

logger = logging.getLogger("app.requests")


class JsonLines(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        line: dict[str, Any] = {
            "time": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        if (current := request_id.get()) is not None:
            line["request_id"] = current
        line.update(getattr(record, "fields", {}))
        if record.exc_info and record.exc_info[0] is not None:
            kind, _, trace = record.exc_info
            line["exception"] = kind.__name__
            line["where"] = [
                f"{frame.filename}:{frame.lineno} {frame.name}"
                for frame in traceback.extract_tb(trace)
            ]
        return json.dumps(line, ensure_ascii=False)


def configure_logging() -> None:
    """Send every logger, the server's included, to standard output as JSON lines."""
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonLines())
    logging.basicConfig(level=logging.INFO, handlers=[handler], force=True)
    for name in ("uvicorn", "uvicorn.error"):
        server_logger = logging.getLogger(name)
        server_logger.handlers = []
        server_logger.propagate = True
    # The server's own line per request holds the client's address and the query. Ours replaces it.
    logging.getLogger("uvicorn.access").disabled = True


class RequestLog:
    """Gives every request an id, returns it in X-Request-ID, and logs one line."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        # Made here: an id sent by the client could be used to forge log lines.
        current = secrets.token_hex(8)
        token = request_id.set(current)
        started = time.perf_counter()
        status = 500  # what the client gets if nothing was sent before an error

        async def send_with_id(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                MutableHeaders(scope=message)["X-Request-ID"] = current
            await send(message)

        # Read before the app runs: mounting changes the scope on the way in.
        method, path = scope["method"], scope["path"]
        try:
            await self.app(scope, receive, send_with_id)
        finally:
            fields = {
                "method": method,
                "path": path,
                "status": status,
                "ms": round((time.perf_counter() - started) * 1000),
            }
            logger.info("request", extra={"fields": fields})
            request_id.reset(token)
