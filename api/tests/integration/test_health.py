"""GET /api/health, with the database up, down, and silent."""

import asyncio
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import pytest
from pydantic import SecretStr
from sqlalchemy.engine import make_url

from app.config import Settings
from app.main import create_app
from tests.support import assert_error, client_for

DOWN = "The database is not answering. Please try again in a minute."


def at_port(settings: Settings, port: int) -> Settings:
    url = make_url(settings.database_url.get_secret_value()).set(host="127.0.0.1", port=port)
    address = SecretStr(url.render_as_string(hide_password=False))
    return settings.model_copy(update={"database_url": address})


class Proxy:
    """Sits in front of the database and can go silent without closing anything."""

    def __init__(self, host: str, port: int) -> None:
        self.target = (host, port)
        self.silent = False
        self.port = 0
        self.writers: list[asyncio.StreamWriter] = []

    async def handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        self.writers.append(writer)
        if self.silent:
            return
        up_reader, up_writer = await asyncio.open_connection(*self.target)
        self.writers.append(up_writer)
        await asyncio.gather(self.copy(reader, up_writer), self.copy(up_reader, writer))

    async def copy(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            while data := await reader.read(65536):
                if not self.silent:
                    writer.write(data)
        except ConnectionError:
            pass
        writer.close()


@asynccontextmanager
async def proxy_to(host: str, port: int) -> AsyncIterator[Proxy]:
    proxy = Proxy(host, port)
    server = await asyncio.start_server(proxy.handle, "127.0.0.1", 0)
    proxy.port = server.sockets[0].getsockname()[1]
    yield proxy
    for writer in proxy.writers:
        writer.close()
    server.close()


async def test_health_is_ok(db_settings: Settings) -> None:
    async with client_for(create_app(db_settings)) as client:
        response = await client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok"}


async def test_database_down(settings: Settings, unused_tcp_port: int) -> None:
    async with client_for(create_app(at_port(settings, unused_tcp_port))) as client:
        response = await client.get("/api/health")
    assert assert_error(response, 503, "BUSY")["message"] == DOWN


@pytest.mark.parametrize("connected_before", [False, True])
async def test_a_silent_database_is_reported_within_five_seconds(
    db_settings: Settings, connected_before: bool
) -> None:
    url = make_url(db_settings.database_url.get_secret_value())
    async with proxy_to(url.host or "", url.port or 5432) as proxy:
        async with client_for(create_app(at_port(db_settings, proxy.port))) as client:
            if connected_before:
                assert (await client.get("/api/health")).status_code == 200
            proxy.silent = True
            started = time.monotonic()
            response = await client.get("/api/health")
            assert time.monotonic() - started < 5.5
            assert assert_error(response, 503, "BUSY")["message"] == DOWN
