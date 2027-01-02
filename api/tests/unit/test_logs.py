"""One JSON line for each request, and nothing private in any of them (R17)."""

import asyncio
import io
import logging
import os
import signal
import socket
import subprocess
import sys
import time
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime

import httpx
import pytest
from fastapi import APIRouter, FastAPI
from fastapi.responses import StreamingResponse
from sqlalchemy.exc import IntegrityError

from app.config import Settings
from app.main import create_app
from tests.support import API_DIR, client_for, json_lines, server_env

PRIVATE = "zebedee-token"


def app_with_routes(settings: Settings) -> FastAPI:
    app = create_app(settings)
    inner = APIRouter(prefix="/links")

    @inner.get("/{token}")
    async def link(token: str) -> None: ...

    @inner.get("/{token}/boom")
    async def boom(token: str) -> None:
        try:
            raise KeyError(token)
        except KeyError as error:
            raise ValueError(f"no such link {token}") from error

    @inner.get("/{token}/sql")
    async def sql(token: str) -> None:
        raise IntegrityError("INSERT", {"token": token}, Exception(f"Key ({token}) exists"))

    @inner.get("/{token}/half")
    async def half(token: str) -> StreamingResponse:
        async def body() -> AsyncIterator[bytes]:
            yield b"first part"
            raise ValueError(token)

        return StreamingResponse(body())

    outer = APIRouter(prefix="/api")
    outer.include_router(inner)
    app.include_router(outer)
    return app


async def test_one_line_for_each_request(settings: Settings, log_output: io.StringIO) -> None:
    async with client_for(app_with_routes(settings)) as client:
        response = await client.get(
            f"/api/links/{PRIVATE}",
            params={"email": PRIVATE},
            headers={"X-Invite-Token": PRIVATE, "X-Request-ID": PRIVATE},
        )
    assert response.status_code == 200
    [line] = json_lines(log_output.getvalue())
    assert line["message"] == "request"
    assert line["method"] == "GET"
    assert line["route"] == "/api/links/{token}"
    assert line["status"] == 200
    assert line["duration_ms"] >= 0
    assert line["request_id"] == response.headers["x-request-id"]
    assert PRIVATE not in log_output.getvalue()


async def test_404_and_405(settings: Settings, log_output: io.StringIO) -> None:
    async with client_for(app_with_routes(settings)) as client:
        await client.get(f"/api/{PRIVATE}")
        await client.post(f"/api/links/{PRIVATE}")
        await client.request(PRIVATE.upper(), "/api/health")
    lines = json_lines(log_output.getvalue())
    assert [(line["route"], line["status"]) for line in lines] == [
        (None, 404),
        ("/api/links/{token}", 405),
        ("/api/health", 405),
    ]
    assert lines[2]["method"] == "OTHER"
    assert PRIVATE not in log_output.getvalue().lower()


@pytest.mark.parametrize(
    ("path", "types"),
    [
        ("boom", ["ValueError", "KeyError"]),
        ("sql", ["sqlalchemy.exc.IntegrityError"]),
    ],
)
async def test_an_exception_is_logged_without_its_text(
    settings: Settings, log_output: io.StringIO, path: str, types: list[str]
) -> None:
    async with client_for(app_with_routes(settings)) as client:
        response = await client.get(f"/api/links/{PRIVATE}/{path}")
    assert response.status_code == 500
    error, request = json_lines(log_output.getvalue())
    assert error["severity"] == "ERROR"
    assert [item["type"] for item in error["exception"]] == types
    assert any("test_logs.py" in frame for frame in error["exception"][0]["frames"])
    assert request["status"] == 500
    assert error["request_id"] == request["request_id"] == response.headers["x-request-id"]
    assert PRIVATE not in log_output.getvalue()


async def test_a_failure_after_the_response_started(
    settings: Settings, log_output: io.StringIO
) -> None:
    async with client_for(app_with_routes(settings)) as client:
        with pytest.raises(RuntimeError) as caught:
            await client.get(f"/api/links/{PRIVATE}/half")
    # The server logs whatever escapes, so the escaping error must be a clean one.
    assert PRIVATE not in str(caught.value)
    assert caught.value.__context__ is None
    assert caught.value.__cause__ is None
    assert len(json_lines(log_output.getvalue())) == 2
    assert PRIVATE not in log_output.getvalue()


async def test_exceptions_logged_by_libraries_are_clean_too(
    settings: Settings, log_output: io.StringIO
) -> None:
    create_app(settings)

    async def fail() -> None:
        raise ValueError(PRIVATE)

    try:
        await fail()
    except ValueError:
        logging.getLogger("uvicorn.error").exception("Exception in ASGI application\n")

    # asyncio puts the text of the exception in its own message.
    asyncio.get_running_loop().call_exception_handler(
        {"message": f"never retrieved {PRIVATE}", "exception": ValueError(PRIVATE)}
    )
    lines = json_lines(log_output.getvalue())
    assert [line["exception"][0]["type"] for line in lines] == ["ValueError", "ValueError"]
    assert PRIVATE not in log_output.getvalue()


def test_ids_and_times_can_be_logged(
    log_output: io.StringIO, capsys: pytest.CaptureFixture[str]
) -> None:
    """A value JSON cannot hold must not lose the line, or print the record to stderr instead."""
    event_id, now = uuid.uuid4(), datetime.now(UTC)
    fields = {"event_id": event_id, "at": now}
    logging.getLogger("app.test").warning("seats changed", extra={"fields": fields})
    assert capsys.readouterr().err == ""
    [line] = json_lines(log_output.getvalue())
    assert line["event_id"] == str(event_id)
    assert datetime.fromisoformat(line["at"]) == now


def test_the_real_server_prints_only_clean_json_lines() -> None:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    server = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1"]
        + ["--port", str(port)],
        cwd=API_DIR,
        env=server_env(PYTHONUNBUFFERED="1"),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        url = f"http://127.0.0.1:{port}/api/{PRIVATE}?email={PRIVATE}"
        deadline = time.monotonic() + 20
        while True:
            try:
                response = httpx.get(url, trust_env=False)
                break
            except httpx.ConnectError:
                assert server.poll() is None and time.monotonic() < deadline
                time.sleep(0.1)
    finally:
        os.kill(server.pid, signal.SIGTERM)
        stdout, stderr = server.communicate(timeout=20)
    assert response.status_code == 404
    requests = [line for line in json_lines(stdout) if line["message"] == "request"]
    assert [(line["route"], line["status"]) for line in requests] == [(None, 404)]
    assert PRIVATE not in stdout + stderr
    # Uvicorn's first two lines come before the app is loaded. They hold no request.
    assert "HTTP/1.1" not in stdout + stderr


def test_a_badly_written_log_call_never_shows_its_arguments(
    log_output: io.StringIO, capsys: pytest.CaptureFixture[str]
) -> None:
    class Guest:
        def __str__(self) -> str:
            return "zebedee"

    logger = logging.getLogger("app.test")
    logger.warning("no place for this", "zebedee")
    logger.warning("a guest", extra={"fields": {"guest": Guest()}})
    first, second = json_lines(log_output.getvalue())
    assert "badly written log call" in first["message"]
    assert second["guest"] == "<Guest>"
    assert "zebedee" not in log_output.getvalue() + capsys.readouterr().err
