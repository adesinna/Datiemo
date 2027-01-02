"""T01 and T05."""

import asyncio

from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import pool, text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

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


async def test_t05_check_constraints_say_the_same_in_the_models(db_engine: AsyncEngine) -> None:
    """`alembic check` compares check constraints by name only, so a wrong limit passes it."""
    rules = text(
        "SELECT conrelid::regclass::text || ' ' || conname, pg_get_constraintdef(oid)"
        " FROM pg_constraint WHERE contype = 'c' AND connamespace = CAST(:schema AS regnamespace)"
    )

    async with db_engine.connect() as connection:
        # Nothing here is committed. The models go into a schema of their own.
        found = {}
        for schema in ("public", "from_models"):
            if schema == "from_models":
                await connection.execute(text("CREATE SCHEMA from_models"))
            await connection.execute(text(f"SET LOCAL search_path TO {schema}"))
            if schema == "from_models":
                await connection.run_sync(Base.metadata.create_all)
            rows = await connection.execute(rules, {"schema": schema})
            found[schema] = {name: rule for name, rule in rows}
    assert found["public"]
    assert found["from_models"] == found["public"]
