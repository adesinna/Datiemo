import io
import logging
import os
from collections.abc import AsyncIterator, Iterator

import pytest
from alembic.config import Config
from sqlalchemy import pool, text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine, create_async_engine

from alembic import command
from tests.support import API_DIR, APP_ENV, require_test_database

# Set before anything imports app.main, so no test can reach the real database by accident.
os.environ.update(APP_ENV)

from app.config import Settings, load_settings  # noqa: E402
from app.logs import JsonFormatter  # noqa: E402


@pytest.fixture
def settings() -> Settings:
    """Settings with a made-up database address."""
    return load_settings()


@pytest.fixture
def log_output() -> Iterator[io.StringIO]:
    """Everything that reaches the log, as the server would print it."""
    output = io.StringIO()
    handler = logging.StreamHandler(output)
    handler.setFormatter(JsonFormatter())
    logging.getLogger().addHandler(handler)
    yield output
    logging.getLogger().removeHandler(handler)


@pytest.fixture(scope="session")
def test_database_url() -> str:
    url = os.environ.get("TEST_DATABASE_URL", "")
    if not url:
        pytest.fail("TEST_DATABASE_URL is not set", pytrace=False)
    return require_test_database(url)


@pytest.fixture(scope="session")
def alembic_config(test_database_url: str) -> Config:
    config = Config(API_DIR / "alembic.ini")
    config.attributes["database_url"] = test_database_url
    return config


@pytest.fixture(scope="session")
def migrated_database(alembic_config: Config, test_database_url: str) -> str:
    """The test database with every migration applied. Runs once."""
    command.upgrade(alembic_config, "head")
    return test_database_url


async def empty_tables(connection: AsyncConnection) -> None:
    names = await connection.scalars(
        text(
            "SELECT format('%I.%I', schemaname, tablename) FROM pg_tables"
            " WHERE schemaname = 'public' AND tablename <> 'alembic_version'"
        )
    )
    if tables := ", ".join(names):
        await connection.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))


@pytest.fixture
async def db_engine(migrated_database: str) -> AsyncIterator[AsyncEngine]:
    """A plain connection to the test database, for checks made outside the app.

    Every table except alembic_version is emptied first.
    """
    engine = create_async_engine(migrated_database, poolclass=pool.NullPool)
    async with engine.begin() as connection:
        await empty_tables(connection)
    yield engine
    await engine.dispose()


@pytest.fixture
def db_settings(
    db_engine: AsyncEngine, migrated_database: str, monkeypatch: pytest.MonkeyPatch
) -> Settings:
    """Settings for an app that uses the test database. The tables start empty."""
    monkeypatch.setenv("DATABASE_URL", migrated_database)
    return load_settings()
