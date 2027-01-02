"""T01 and T05."""

import asyncio

from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import pool, text
from sqlalchemy.ext.asyncio import create_async_engine

from alembic import command
from app.models import Base


async def run(url: str, *statements: str) -> list[str]:
    """Run the statements and return the first column of the last one."""
    engine = create_async_engine(url, poolclass=pool.NullPool)
    rows: list[str] = []
    try:
        async with engine.begin() as connection:
            for statement in statements:
                result = await connection.execute(text(statement))
                rows = [str(row[0]) for row in result] if result.returns_rows else []
    finally:
        await engine.dispose()
    return rows


TABLES = "SELECT tablename FROM pg_tables WHERE schemaname = 'public'"


def test_t01_migrations_run_on_an_empty_database(
    alembic_config: Config, test_database_url: str
) -> None:
    empty = ("DROP SCHEMA public CASCADE", "CREATE SCHEMA public", TABLES)
    assert asyncio.run(run(test_database_url, *empty)) == []

    command.upgrade(alembic_config, "head")

    tables = set(asyncio.run(run(test_database_url, TABLES)))
    assert tables == {*Base.metadata.tables, "alembic_version"}
    head = ScriptDirectory.from_config(alembic_config).get_current_head()
    version = asyncio.run(run(test_database_url, "SELECT version_num FROM alembic_version"))
    assert head is not None
    assert version == [head]


def test_t05_models_match_the_database(alembic_config: Config, migrated_database: str) -> None:
    command.check(alembic_config)
