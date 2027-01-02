import asyncio
from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.db import DatabaseUnavailable, SessionDep

# Dropping a connection that went silent takes SQLAlchemy 2 seconds more, and the answer should come
# within about 5.
HEALTH_TIMEOUT_SECONDS = 2.5

router = APIRouter()


class Health(BaseModel):
    status: Literal["ok"]
    database: Literal["ok"]


@router.get("/health")
async def health(session: SessionDep) -> Health:
    """Says whether the API can reach the database."""
    try:
        async with asyncio.timeout(HEALTH_TIMEOUT_SECONDS):
            await session.execute(text("SELECT 1"))
    except (SQLAlchemyError, TimeoutError) as error:
        raise DatabaseUnavailable from error
    return Health(status="ok", database="ok")
