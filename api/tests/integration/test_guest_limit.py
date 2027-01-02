"""R2 in the database. `alembic check` (T05) cannot see triggers, so they are tested here."""

import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

ADD_GUEST = text(
    "INSERT INTO guests (event_id, invite_id, full_name, sort_order)"
    " VALUES (:event, :invite, 'Made-up Guest', :sort_order)"
)


async def add_full_invite(connection: AsyncConnection) -> dict[str, uuid.UUID]:
    """An invite for two people, with both already added."""
    user = await connection.scalar(
        text(
            "INSERT INTO users (email, full_name, password_hash)"
            " VALUES ('host@example.test', 'Made-up Host', 'x') RETURNING id"
        )
    )
    event = await connection.scalar(
        text(
            "INSERT INTO events (name, type, starts_at, timezone, rsvp_deadline, created_by)"
            " VALUES ('Made-up Event', 'other', now() + interval '2 days', 'UTC', now(), :user)"
            " RETURNING id"
        ),
        {"user": user},
    )
    invite = await connection.scalar(
        text(
            "INSERT INTO invites (event_id, label, max_guests, token_hash, created_by)"
            " VALUES (:event, 'Made-up Party', 2, sha256('made-up'), :user) RETURNING id"
        ),
        {"event": event, "user": user},
    )
    assert event and invite
    ids = {"event": event, "invite": invite}
    for sort_order in (1, 2):
        await connection.execute(ADD_GUEST, {**ids, "sort_order": sort_order})
    return ids


async def test_the_database_refuses_one_guest_too_many(db_engine: AsyncEngine) -> None:
    async with db_engine.connect() as connection:
        ids = await add_full_invite(connection)
        with pytest.raises(IntegrityError) as error:
            await connection.execute(ADD_GUEST, {**ids, "sort_order": 3})
        assert getattr(error.value.orig, "sqlstate", None) == "23514"


async def test_the_limit_cannot_go_below_the_guests_already_added(db_engine: AsyncEngine) -> None:
    change = text("UPDATE invites SET max_guests = :number WHERE id = :invite")
    async with db_engine.connect() as connection:
        ids = await add_full_invite(connection)
        await connection.execute(change, {"number": 3, "invite": ids["invite"]})
        with pytest.raises(IntegrityError) as error:
            await connection.execute(change, {"number": 1, "invite": ids["invite"]})
        assert getattr(error.value.orig, "sqlstate", None) == "23514"
