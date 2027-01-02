"""AppError, and the handlers that give every error the shape in PLAN.md section 7.1."""

import logging
from http import HTTPStatus
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy.exc import SQLAlchemyError
from starlette.exceptions import HTTPException

from app.db import DatabaseUnavailable, is_busy

logger = logging.getLogger("app.errors")

DATABASE_DOWN = "The database is not answering. Please try again in a minute."
BUSY = "We are very busy right now. Please try again in a minute."
INTERNAL = "Something went wrong on our side. Please try again."
INVALID = "Some of this is not valid. Please check it and try again."

# For errors raised by FastAPI itself: status -> (code, message).
HTTP_ERRORS = {
    404: ("NOT_FOUND", "We could not find that."),
    405: ("METHOD_NOT_ALLOWED", "That action is not allowed here."),
    429: ("RATE_LIMITED", "Too many tries. Please wait a few minutes and try again."),
    500: ("INTERNAL", INTERNAL),
    503: ("BUSY", BUSY),
}

# Plain words for the common Pydantic errors. Pydantic's own text can repeat what the guest typed,
# so it is never shown. Only the limits in {braces} are filled in.
FIELD_MESSAGES = {
    "missing": "This is needed.",
    "extra_forbidden": "This has a field we do not know.",
    "json_invalid": "This could not be read.",
    "string_too_short": "Use at least {min_length} characters.",
    "string_too_long": "Use at most {max_length} characters.",
    "too_short": "Add at least {min_length}.",
    "too_long": "Use at most {max_length}.",
    "greater_than": "This must be more than {gt}.",
    "greater_than_equal": "This must be {ge} or more.",
    "less_than": "This must be less than {lt}.",
    "less_than_equal": "This must be {le} or less.",
    "int_parsing": "This must be a whole number.",
    "int_type": "This must be a whole number.",
    "int_from_float": "This must be a whole number.",
    "string_type": "This must be text.",
    "bool_parsing": "This must be true or false.",
    "bool_type": "This must be true or false.",
    "literal_error": "Pick one of the choices.",
    "enum": "Pick one of the choices.",
}


class ErrorBody(BaseModel):
    code: str
    message: str
    details: dict[str, Any] | None = None


class ErrorResponse(BaseModel):
    error: ErrorBody


# Any route can return these, so they are in the OpenAPI description of every route.
COMMON_RESPONSES: dict[int | str, dict[str, Any]] = {
    422: {"model": ErrorResponse, "description": "VALIDATION"},
    429: {"model": ErrorResponse, "description": "RATE_LIMITED"},
    500: {"model": ErrorResponse, "description": "INTERNAL"},
    503: {"model": ErrorResponse, "description": "BUSY"},
}


class AppError(Exception):
    """An error a route raises on purpose. Guests can read the message."""

    def __init__(
        self, code: str, message: str, status: int, details: dict[str, Any] | None = None
    ) -> None:
        super().__init__(code)
        self.code = code
        self.message = message
        self.status = status
        self.details = details


def error_response(
    code: str, message: str, status: int, details: dict[str, Any] | None = None
) -> JSONResponse:
    error = ErrorBody(code=code, message=message, details=details)
    body = ErrorResponse(error=error).model_dump(mode="json", exclude_none=details is None)
    return JSONResponse(body, status_code=status)


def internal_error() -> JSONResponse:
    return error_response("INTERNAL", INTERNAL, 500)


def add_error_handlers(app: FastAPI) -> None:
    """An error with no handler here becomes a 500 in app/logs.py."""

    @app.exception_handler(AppError)
    async def app_error(_: Request, error: AppError) -> JSONResponse:
        return error_response(error.code, error.message, error.status, error.details)

    @app.exception_handler(HTTPException)
    async def http_error(_: Request, error: HTTPException) -> JSONResponse:
        if error.status_code == 400:
            # FastAPI's answer to a body it cannot decode.
            return invalid([{"field": "body", "message": FIELD_MESSAGES["json_invalid"]}])
        fallback = (HTTPStatus(error.status_code).name, "That did not work.")
        code, message = HTTP_ERRORS.get(error.status_code, fallback)
        response = error_response(code, message, error.status_code)
        response.headers.update(error.headers or {})
        return response

    @app.exception_handler(RequestValidationError)
    async def validation_error(_: Request, error: RequestValidationError) -> JSONResponse:
        return invalid([describe_field(item) for item in error.errors()])

    @app.exception_handler(DatabaseUnavailable)
    async def database_unavailable(_: Request, error: DatabaseUnavailable) -> JSONResponse:
        logger.warning("database unavailable", exc_info=error)
        return error_response("BUSY", DATABASE_DOWN, 503)

    @app.exception_handler(TimeoutError)
    async def timed_out(_: Request, error: TimeoutError) -> JSONResponse:
        logger.warning("timed out", exc_info=error)
        return error_response("BUSY", BUSY, 503)

    @app.exception_handler(SQLAlchemyError)
    async def database_error(_: Request, error: SQLAlchemyError) -> JSONResponse:
        if not is_busy(error):
            raise error
        logger.warning("database busy", exc_info=error)
        return error_response("BUSY", BUSY, 503)


def invalid(fields: list[dict[str, str]]) -> JSONResponse:
    return error_response("VALIDATION", INVALID, 422, {"fields": fields})


def describe_field(item: dict[str, Any]) -> dict[str, str]:
    """Name the field and say what is wrong, without repeating what was sent."""
    kind = item["type"]
    path = [str(part) for part in item["loc"]]
    if kind == "json_invalid":
        path = path[:1]  # the rest is a position in the text
    elif kind == "extra_forbidden":
        path = path[:-1]  # the last part is a name the sender made up
    if len(path) > 1:
        path = path[1:]  # drop "body", "query", "path" or "header"
    message = FIELD_MESSAGES.get(kind, "This is not valid.").format_map(item.get("ctx", {}))
    return {"field": ".".join(path), "message": message}
