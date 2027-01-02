"""Logs: JSON lines on stdout, and one line for each request.

R17: names, emails, link tokens and dietary notes never go into logs. So a request is logged by
its route template and never its real path, and an exception by its type and place in the code and
never its text, which can hold anything.
"""

import json
import logging
import sys
import time
import traceback
import uuid
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any

from fastapi import FastAPI
from fastapi.routing import iter_route_contexts
from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.errors import internal_error

METHODS = {"GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"}
MAX_FRAMES = 15

logger = logging.getLogger("app.request")
request_id_var: ContextVar[str | None] = ContextVar("request_id", default=None)


class JsonFormatter(logging.Formatter):
    """One JSON object for each record. Add values with extra={"fields": {...}}."""

    def format(self, record: logging.LogRecord) -> str:
        line: dict[str, Any] = {
            "time": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "severity": record.levelname,
            "logger": record.name,
            # asyncio puts the text of exceptions in its messages.
            "message": "asyncio error" if record.name == "asyncio" else message_of(record),
        }
        if request_id := request_id_var.get():
            line["request_id"] = request_id
        line.update(getattr(record, "fields", {}))
        if record.exc_info and record.exc_info[1]:
            line["exception"] = describe_exception(record.exc_info[1])
        return json.dumps(line, default=as_json)


def message_of(record: logging.LogRecord) -> str:
    try:
        return record.getMessage().strip()
    except Exception:
        # The arguments do not fit the message. Name the place, and never show the arguments.
        return f"badly written log call at {record.pathname}:{record.lineno}"


def as_json(value: object) -> str:
    """For values JSON cannot hold. Anything unexpected is named by its type only."""
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, datetime):
        return value.isoformat()
    return f"<{type(value).__name__}>"


def describe_exception(error: BaseException) -> list[dict[str, Any]]:
    """The exception and its causes: types and places in the code, never the text."""
    found: list[dict[str, Any]] = []
    seen: set[int] = set()
    current: BaseException | None = error
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        kind = type(current)
        name = kind.__qualname__
        item: dict[str, Any] = {
            "type": name if kind.__module__ == "builtins" else f"{kind.__module__}.{name}",
            "frames": [
                f"{frame.filename}:{frame.lineno} {frame.name}"
                for frame in traceback.extract_tb(current.__traceback__)[-MAX_FRAMES:]
            ],
        }
        if sqlstate := getattr(current, "sqlstate", None):
            item["sqlstate"] = sqlstate
        found.append(item)
        hidden = current.__suppress_context__
        current = current.__cause__ or (None if hidden else current.__context__)
    return found


def configure_logging() -> None:
    """Send every log through JsonFormatter. Safe to call more than once.

    Uvicorn sets up its own logs just before it loads the app, so this runs after it and wins.
    """
    # If a log call fails, Python would print its arguments to stderr.
    logging.raiseExceptions = False
    root = logging.getLogger()
    if not any(isinstance(handler.formatter, JsonFormatter) for handler in root.handlers):
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(JsonFormatter())
        root.addHandler(handler)
    # Libraries at INFO can log addresses and queries.
    root.setLevel(logging.WARNING)
    logging.getLogger("app").setLevel(logging.INFO)

    for name in ("uvicorn", "uvicorn.error"):
        uvicorn_logger = logging.getLogger(name)
        uvicorn_logger.handlers.clear()
        uvicorn_logger.propagate = True
    # The access log prints raw paths and queries. RequestLogMiddleware replaces it.
    access = logging.getLogger("uvicorn.access")
    access.handlers.clear()
    access.propagate = False
    access.disabled = True


class ResponseInterrupted(RuntimeError):
    """A response failed after it had started. The server must drop the connection."""


class RequestLogMiddleware:
    """Logs each request, and turns an unexpected error into a 500.

    The error stops here. If it went on to the server, the server would log its text.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request_id = uuid.uuid4().hex
        token = request_id_var.set(request_id)
        started = time.perf_counter()
        status: int | None = None
        failed = interrupted = False

        async def send_with_id(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                MutableHeaders(scope=message)["X-Request-ID"] = request_id
            await send(message)

        try:
            try:
                await self.app(scope, receive, send_with_id)
            except Exception as error:
                logger.error("unexpected error", exc_info=error)
                failed = True
            if failed:
                interrupted = status is not None
                if not interrupted:
                    await internal_error()(scope, receive, send_with_id)
        finally:
            method = scope["method"]
            fields = {
                "method": method if method in METHODS else "OTHER",
                "route": route_template(scope),
                "status": status,
                "duration_ms": round((time.perf_counter() - started) * 1000, 1),
            }
            logger.info("request", extra={"fields": fields})
            request_id_var.reset(token)
        if interrupted:
            raise ResponseInterrupted("The response failed after it had started")


def route_template(scope: Scope) -> str | None:
    """The route as written in the code, such as /api/events/{event_id}. None if none matched."""
    route = scope.get("route")
    if route is None:
        return None
    app: FastAPI = scope["app"]
    # The route itself does not know the prefix of the router it was included with.
    for context in iter_route_contexts(app.routes):
        if context.original_route is route:
            return context.path
    return None
