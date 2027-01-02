"""The database engine, and one session for each request."""

from collections.abc import AsyncIterator
from typing import Annotated, Any

import asyncpg  # type: ignore[import-untyped]
from fastapi import Depends, Request
from sqlalchemy import ExceptionContext, event
from sqlalchemy.exc import DBAPIError
from sqlalchemy.exc import TimeoutError as PoolTimeoutError
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.config import Settings

CONNECT_TIMEOUT_SECONDS = 4
POOL_TIMEOUT_SECONDS = 5
# The limits below run inside PostgreSQL, so they cannot help when the network to it goes silent.
# This one is ours. It is longer than statement_timeout, so PostgreSQL gets to answer first.
COMMAND_TIMEOUT_SECONDS = 12

# In milliseconds. The last one stops a stuck request from blocking a whole event.
SERVER_SETTINGS = {
    "lock_timeout": "5000",
    "statement_timeout": "10000",
    "idle_in_transaction_session_timeout": "15000",
}

# PostgreSQL error codes that mean "try again in a minute".
BUSY_SQLSTATES = {
    "55P03",  # waited too long for a lock
    "57014",  # the statement took too long
    "25P03",  # idle in a transaction for too long
    "40P01",  # deadlock
    "53300",  # too many connections
    "57P01",  # shutting down
    "57P02",  # crashed
    "57P03",  # starting up
}


class DatabaseUnavailable(Exception):
    """The database could not be reached. The real reason is in __cause__."""


def create_engine(settings: Settings) -> AsyncEngine:
    """Make the engine. It does not connect until it is first used."""
    engine = create_async_engine(
        settings.database_url.get_secret_value(),
        pool_size=settings.db_pool_size,
        max_overflow=0,
        pool_timeout=POOL_TIMEOUT_SECONDS,
        pool_pre_ping=True,
        hide_parameters=True,  # keeps guests' details out of error messages
        connect_args={
            "timeout": CONNECT_TIMEOUT_SECONDS,
            "command_timeout": COMMAND_TIMEOUT_SECONDS,
            "server_settings": SERVER_SETTINGS,
        },
    )

    @event.listens_for(engine.sync_engine, "do_connect")
    def connect(dialect: Any, _record: Any, args: Any, options: Any) -> Any:
        # A refused or silent address raises a plain OSError here. Name it, so that it is not
        # mixed up with an OSError from a file or another service.
        try:
            return dialect.connect(*args, **options)
        except (OSError, asyncpg.PostgresError, asyncpg.InterfaceError) as error:
            raise DatabaseUnavailable from error

    @event.listens_for(engine.sync_engine, "handle_error")
    def drop_silent_connection(context: ExceptionContext) -> None:
        # Otherwise the rollback would wait on the same silent connection all over again.
        if isinstance(context.original_exception, TimeoutError):
            context.is_disconnect = True

    return engine


async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    """One session for each request. Routes commit. Anything else is rolled back."""
    sessions: async_sessionmaker[AsyncSession] = request.app.state.sessions
    async with sessions() as session:
        yield session


# scope="function" closes the session before the response is sent. Otherwise a slow phone would
# hold a connection, and any locks, while it reads the reply.
SessionDep = Annotated[AsyncSession, Depends(get_session, scope="function")]


def is_busy(error: Exception) -> bool:
    """True when a database error is about load or the connection, and not a bug."""
    if isinstance(error, PoolTimeoutError):
        return True
    if not isinstance(error, DBAPIError):
        return False
    sqlstate = getattr(error.orig, "sqlstate", None) or ""
    lost = error.connection_invalidated or sqlstate.startswith("08")
    return lost or sqlstate in BUSY_SQLSTATES
