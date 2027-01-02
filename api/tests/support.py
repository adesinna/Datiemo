"""Small helpers shared by the tests."""

import json
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import httpx
from fastapi import FastAPI
from sqlalchemy.dialects.postgresql.asyncpg import PGDialect_asyncpg
from sqlalchemy.engine import make_url

API_DIR = Path(__file__).resolve().parents[1]

# Made-up settings. No test ever reads the real ones.
APP_ENV = {
    "APP_ENV": "development",
    "APP_BASE_URL": "http://app.example.test",
    "DATABASE_URL": "postgresql+asyncpg://user:db-secret-value@db.example.test:5432/datiemo",
    "LINK_SECRET": "link-secret-value",
}


def require_test_database(url: str) -> str:
    """Return the address only if it really connects to a database named *_test."""
    dialect: Any = PGDialect_asyncpg
    _, options = dialect().create_connect_args(make_url(url))
    name = options.get("database")
    if not isinstance(name, str) or not name.endswith("_test"):
        raise RuntimeError("Refusing to run: the database name must end in _test")
    return url


def server_env(**changes: str) -> dict[str, str]:
    """The environment for a real server process."""
    return {**os.environ, **APP_ENV, **changes}


@asynccontextmanager
async def client_for(app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    """Calls the app in this process. An exception that escapes the app fails the test."""
    transport = httpx.ASGITransport(app=app)
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=transport, base_url="http://api.example.test") as client,
    ):
        yield client


def assert_error(response: httpx.Response, status: int, code: str) -> dict[str, Any]:
    """Check the shape in PLAN.md section 7.1 and return the error."""
    assert response.status_code == status, response.text
    assert response.headers["content-type"] == "application/json"
    body = response.json()
    assert set(body) == {"error"}
    error: dict[str, Any] = body["error"]
    assert set(error) <= {"code", "message", "details"}
    assert error["code"] == code
    assert isinstance(error["message"], str) and error["message"]
    assert isinstance(error.get("details", {}), dict)
    return error


def json_lines(text: str) -> list[dict[str, Any]]:
    """Every line must be JSON."""
    return [json.loads(line) for line in text.splitlines() if line]
