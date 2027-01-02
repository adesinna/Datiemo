"""T02: every error has the shape in PLAN.md section 7.1, and shows nothing private."""

from collections.abc import AsyncIterator
from typing import Annotated, Any, Literal

import httpx
import pytest
from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.exc import TimeoutError as PoolTimeoutError

from app.config import Settings
from app.db import DatabaseUnavailable
from app.errors import AppError
from app.main import create_app
from tests.support import assert_error, client_for

TYPED = "Zebedee"


class Guest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(max_length=3)


class Reply(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    answer: Literal["yes", "no"]
    guests: list[Guest]
    note: str = ""

    @field_validator("note")
    @classmethod
    def refuse_note(cls, value: str) -> str:
        if value:
            raise ValueError(f"bad note: {value}")
        return value


class DriverError(Exception):
    sqlstate: str | None = None


def driver_error(sqlstate: str) -> DriverError:
    error = DriverError(f"driver text about {TYPED}")
    error.sqlstate = sqlstate
    return error


def add_routes(app: FastAPI) -> None:
    @app.post("/api/reply")
    async def reply(body: Reply) -> None: ...

    @app.get("/api/count")
    async def count(size: Annotated[int, Query()]) -> None: ...

    @app.get("/api/boom")
    async def boom() -> None:
        raise RuntimeError(f"SELECT secrets FROM {TYPED}")

    @app.get("/api/bad-response")
    async def bad_response() -> Guest:
        return {"name": TYPED}  # type: ignore[return-value]

    @app.get("/api/taken")
    async def taken() -> None:
        raise AppError("SEAT_TAKEN", "Seat 4C was just taken.", 409, {"seat_ids": ["a"]})

    @app.get("/api/plain")
    async def plain() -> None:
        raise AppError("EVENT_ARCHIVED", "This event is archived.", 409)

    @app.get("/api/http/{status}")
    async def http_error(status: int) -> None:
        raise HTTPException(status, detail=f"detail about {TYPED}")

    @app.get("/api/sql/{sqlstate}")
    async def sql_error(sqlstate: str) -> None:
        kind = IntegrityError if sqlstate.startswith("23") else OperationalError
        raise kind("SELECT 1", {"name": TYPED}, driver_error(sqlstate))

    @app.get("/api/pool-full")
    async def pool_full() -> None:
        raise PoolTimeoutError("QueuePool limit reached")

    @app.get("/api/no-database")
    async def no_database() -> None:
        raise DatabaseUnavailable


@pytest.fixture
async def client(settings: Settings) -> AsyncIterator[httpx.AsyncClient]:
    app = create_app(settings)
    add_routes(app)
    async with client_for(app) as http:
        yield http


async def test_404(client: httpx.AsyncClient) -> None:
    response = await client.get(f"/api/{TYPED}")
    error = assert_error(response, 404, "NOT_FOUND")
    assert "details" not in error
    assert TYPED not in response.text


async def test_a_trailing_slash_is_a_404_and_not_a_redirect(client: httpx.AsyncClient) -> None:
    # A redirect would send the browser to the API's own private address.
    assert_error(await client.get("/api/health/"), 404, "NOT_FOUND")


async def test_405_keeps_the_allow_header(client: httpx.AsyncClient) -> None:
    response = await client.delete("/api/health")
    assert_error(response, 405, "METHOD_NOT_ALLOWED")
    assert "GET" in response.headers["allow"]


async def test_500(client: httpx.AsyncClient) -> None:
    response = await client.get("/api/boom")
    assert_error(response, 500, "INTERNAL")
    for private in (TYPED, "SELECT", "RuntimeError", "Traceback"):
        assert private not in response.text


async def test_a_response_that_breaks_its_own_model_is_a_500(client: httpx.AsyncClient) -> None:
    response = await client.get("/api/bad-response")
    assert_error(response, 500, "INTERNAL")
    assert TYPED not in response.text


async def test_422_names_the_fields_and_never_shows_the_values(client: httpx.AsyncClient) -> None:
    body = {
        "email": f"{TYPED}@@example.test",
        "answer": TYPED,
        "guests": [{"name": "Ann"}, {"name": TYPED, TYPED: 1}],
        "note": TYPED,
    }
    response = await client.post("/api/reply", json=body)
    error = assert_error(response, 422, "VALIDATION")
    fields = error["details"]["fields"]
    assert [item["field"] for item in fields] == [
        "email",
        "answer",
        "guests.1.name",
        "guests.1",  # an unknown field: its name is something the guest typed
        "note",
    ]
    assert all(set(item) == {"field", "message"} and item["message"] for item in fields)
    assert TYPED not in response.text


@pytest.mark.parametrize(
    ("content", "field"),
    [(b"", "body"), (f'{{"{TYPED}'.encode(), "body"), (b"\xff\xfe", "body")],
)
async def test_an_unreadable_body_is_422(
    client: httpx.AsyncClient, content: bytes, field: str
) -> None:
    headers = {"content-type": "application/json"}
    response = await client.post("/api/reply", content=content, headers=headers)
    error = assert_error(response, 422, "VALIDATION")
    assert [item["field"] for item in error["details"]["fields"]] == [field]
    assert TYPED not in response.text


async def test_422_for_a_query_value(client: httpx.AsyncClient) -> None:
    response = await client.get("/api/count", params={"size": TYPED})
    error = assert_error(response, 422, "VALIDATION")
    assert error["details"]["fields"][0]["field"] == "size"
    assert TYPED not in response.text


async def test_app_error(client: httpx.AsyncClient) -> None:
    error = assert_error(await client.get("/api/taken"), 409, "SEAT_TAKEN")
    assert error["message"] == "Seat 4C was just taken."
    assert error["details"] == {"seat_ids": ["a"]}
    assert "details" not in assert_error(await client.get("/api/plain"), 409, "EVENT_ARCHIVED")


@pytest.mark.parametrize(
    ("status", "code"),
    [(403, "FORBIDDEN"), (429, "RATE_LIMITED"), (500, "INTERNAL"), (503, "BUSY")],
)
async def test_other_http_errors_hide_their_detail(
    client: httpx.AsyncClient, status: int, code: str
) -> None:
    response = await client.get(f"/api/http/{status}")
    assert_error(response, status, code)
    assert TYPED not in response.text


@pytest.mark.parametrize(
    "path",
    [
        "sql/55P03",  # lock timeout
        "sql/57014",  # statement timeout
        "sql/25P03",  # idle in transaction timeout
        "sql/40P01",  # deadlock
        "sql/53300",  # too many connections
        "sql/57P01",  # the database is shutting down
        "sql/08006",  # connection lost
        "pool-full",
        "no-database",
    ],
)
async def test_database_busy_or_down_is_503(client: httpx.AsyncClient, path: str) -> None:
    response = await client.get(f"/api/{path}")
    assert_error(response, 503, "BUSY")
    for private in (TYPED, "SELECT", "driver"):
        assert private not in response.text


@pytest.mark.parametrize("sqlstate", ["23505", "42P01"])
async def test_other_database_errors_are_500(client: httpx.AsyncClient, sqlstate: str) -> None:
    response = await client.get(f"/api/sql/{sqlstate}")
    assert_error(response, 500, "INTERNAL")
    for private in (TYPED, "SELECT", "driver"):
        assert private not in response.text


def test_openapi_describes_the_real_error_shape(settings: Settings) -> None:
    app = create_app(settings)
    add_routes(app)
    schema: dict[str, Any] = app.openapi()
    assert "HTTPValidationError" not in schema["components"]["schemas"]
    for path, method in (("/api/health", "get"), ("/api/reply", "post")):
        responses = schema["paths"][path][method]["responses"]
        for status in ("422", "429", "500", "503"):
            content = responses[status]["content"]["application/json"]["schema"]
            assert content == {"$ref": "#/components/schemas/ErrorResponse"}
    health = schema["paths"]["/api/health"]["get"]["responses"]["200"]
    ref = health["content"]["application/json"]["schema"]["$ref"].rsplit("/", 1)[-1]
    assert schema["components"]["schemas"][ref]["required"] == ["status", "database"]
