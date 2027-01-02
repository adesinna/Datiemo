"""The engine and session, on real PostgreSQL."""

import asyncio
from collections.abc import AsyncIterator

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession
from starlette.types import Message, Receive, Scope, Send

from app.config import Settings
from app.db import SessionDep, create_engine
from app.main import create_app
from tests.conftest import empty_tables
from tests.support import assert_error, client_for


@pytest.fixture
async def notes(db_engine: AsyncEngine) -> AsyncIterator[str]:
    """A table in its own schema, so `alembic check` never sees it."""
    async with db_engine.begin() as connection:
        await connection.execute(text("DROP SCHEMA IF EXISTS scratch CASCADE"))
        await connection.execute(text("CREATE SCHEMA scratch"))
        await connection.execute(text("CREATE TABLE scratch.notes (id int PRIMARY KEY)"))
    yield "scratch.notes"
    async with db_engine.begin() as connection:
        await connection.execute(text("DROP SCHEMA scratch CASCADE"))


async def count(engine: AsyncEngine, table: str) -> int:
    async with engine.connect() as connection:
        return int(await connection.scalar(text(f"SELECT count(*) FROM {table}")) or 0)


async def test_the_tables_are_emptied_between_tests(db_engine: AsyncEngine) -> None:
    add = text("INSERT INTO rate_limits (key, window_start) VALUES ('made-up', now())")
    async with db_engine.begin() as connection:
        await connection.execute(add)
        await empty_tables(connection)
    assert await count(db_engine, "rate_limits") == 0
    assert await count(db_engine, "alembic_version") == 1


async def test_the_timeouts_are_set_on_every_connection(db_settings: Settings) -> None:
    engine = create_engine(db_settings)
    async with engine.connect() as connection:
        shown = {
            name: await connection.scalar(text(f"SHOW {name}"))
            for name in (
                "lock_timeout",
                "statement_timeout",
                "idle_in_transaction_session_timeout",
            )
        }
    await engine.dispose()
    assert shown == {
        "lock_timeout": "5s",
        "statement_timeout": "10s",
        "idle_in_transaction_session_timeout": "15s",
    }


async def test_the_pool_never_opens_more_than_db_pool_size(db_settings: Settings) -> None:
    engine = create_engine(db_settings.model_copy(update={"db_pool_size": 2}))
    async with engine.connect(), engine.connect():
        third = asyncio.ensure_future(engine.connect().start())
        done, _ = await asyncio.wait([third], timeout=0.5)
        assert not done
        third.cancel()
        await asyncio.gather(third, return_exceptions=True)
    await engine.dispose()


async def test_committed_work_is_kept_and_the_rest_is_rolled_back(
    db_settings: Settings, db_engine: AsyncEngine, notes: str
) -> None:
    app = create_app(db_settings)
    used: list[AsyncSession] = []

    @app.post("/api/notes/{number}")
    async def add(number: int, commit: bool, fail: bool, session: SessionDep) -> None:
        used.append(session)
        await session.execute(text(f"INSERT INTO {notes} VALUES (:id)"), {"id": number})
        if commit:
            await session.commit()
        if fail:
            raise RuntimeError

    async with client_for(app) as client:
        url = "/api/notes"
        forgot = await client.post(f"{url}/1", params={"commit": False, "fail": False})
        assert forgot.status_code == 200
        assert await count(db_engine, notes) == 0

        failed = await client.post(f"{url}/2", params={"commit": False, "fail": True})
        assert_error(failed, 500, "INTERNAL")
        assert await count(db_engine, notes) == 0

        kept = await client.post(f"{url}/3", params={"commit": True, "fail": False})
        assert kept.status_code == 200
        assert await count(db_engine, notes) == 1

    assert len({id(session) for session in used}) == 3


async def test_a_lock_timeout_is_503(
    db_settings: Settings, db_engine: AsyncEngine, notes: str
) -> None:
    app = create_app(db_settings)

    @app.post("/api/lock")
    async def lock(session: SessionDep) -> None:
        await session.execute(text(f"LOCK TABLE {notes}"))

    async with client_for(app) as client, db_engine.connect() as other:
        await other.execute(text(f"LOCK TABLE {notes}"))
        started = asyncio.get_running_loop().time()
        response = await client.post("/api/lock")
        waited = asyncio.get_running_loop().time() - started
        await other.rollback()
        assert_error(response, 503, "BUSY")
        assert 4.5 < waited < 7
        # The connection is clean again, so the next request works.
        assert (await client.post("/api/lock")).status_code == 200


@pytest.mark.parametrize(
    ("setting", "statement"),
    [
        ("statement_timeout", "SELECT pg_sleep(5)"),
        ("idle_in_transaction_session_timeout", "SELECT 1"),
    ],
)
async def test_the_other_timeouts_are_503(
    db_settings: Settings, setting: str, statement: str
) -> None:
    app = create_app(db_settings)

    @app.post("/api/slow")
    async def slow(session: SessionDep) -> None:
        # The real limits are checked above. A short one keeps the test quick.
        await session.execute(text(f"SET LOCAL {setting} = '200ms'"))
        await asyncio.sleep(0.6)
        await session.execute(text(statement))

    async with client_for(app) as client:
        assert_error(await client.post("/api/slow"), 503, "BUSY")
        assert (await client.get("/api/health")).status_code == 200


async def test_a_lost_connection_is_503_and_the_next_request_works(
    db_settings: Settings, db_engine: AsyncEngine
) -> None:
    app = create_app(db_settings)

    @app.post("/api/lost")
    async def lost(session: SessionDep) -> None:
        pid = await session.scalar(text("SELECT pg_backend_pid()"))
        async with db_engine.connect() as other:
            await other.execute(text("SELECT pg_terminate_backend(:pid)"), {"pid": pid})
        await session.execute(text("SELECT 1"))

    async with client_for(app) as client:
        assert_error(await client.post("/api/lost"), 503, "BUSY")
        assert (await client.get("/api/health")).status_code == 200


async def test_the_connection_is_free_before_the_response_is_sent(db_settings: Settings) -> None:
    # A guest on a slow phone must not keep a connection or a lock while reading the reply.
    app = create_app(db_settings)
    in_use: list[int] = []

    @app.get("/api/open")
    async def open_transaction(session: SessionDep) -> None:
        await session.execute(text("SELECT 1"))
        in_use.append(app.state.engine.pool.checkedout())

    async def watched(scope: Scope, receive: Receive, send: Send) -> None:
        async def watch(message: Message) -> None:
            if message["type"] == "http.response.start":
                in_use.append(app.state.engine.pool.checkedout())
            await send(message)

        await app(scope, receive, watch)

    transport = httpx.ASGITransport(app=watched)
    async with httpx.AsyncClient(transport=transport, base_url="http://api.example.test") as client:
        assert (await client.get("/api/open")).status_code == 200
    await app.state.engine.dispose()
    assert in_use == [1, 0]
