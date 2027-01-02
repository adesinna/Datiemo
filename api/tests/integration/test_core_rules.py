"""R1, R2 and R4 in the database, and R17 in the database's own log.

These hold even when the API has a bug, so they are tested without the API.
"""

import asyncio
import uuid
from dataclasses import dataclass

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

ADD_GUEST = text(
    "INSERT INTO guests (event_id, invite_id, full_name, sort_order)"
    " VALUES (:event, :invite, 'Made-up Guest', 1) RETURNING id"
)
ASSIGN = text(
    "INSERT INTO seat_assignments (guest_id, seat_id, event_id) VALUES (:guest, :seat, :event)"
)


@dataclass
class MadeUpEvent:
    event: uuid.UUID
    side: uuid.UUID
    zone: uuid.UUID
    table: uuid.UUID
    seats: list[uuid.UUID]
    invites: list[uuid.UUID]


async def insert(connection: AsyncConnection, sql: str, **values: object) -> uuid.UUID:
    new_id = await connection.scalar(text(f"INSERT INTO {sql} RETURNING id"), values)
    assert isinstance(new_id, uuid.UUID)
    return new_id


async def add_event(connection: AsyncConnection, name: str) -> MadeUpEvent:
    """Two seats, and two invites for one guest each."""
    user = await insert(
        connection,
        "users (email, full_name, password_hash) VALUES (:email, 'Made-up Host', 'x')",
        email=f"{name}@example.test",
    )
    event = await insert(
        connection,
        "events (name, type, starts_at, timezone, rsvp_deadline, created_by)"
        " VALUES (:name, 'other', now() + interval '2 days', 'UTC', now(), :user)",
        name=name,
        user=user,
    )
    side = await insert(
        connection,
        "event_sides (event_id, position, label) VALUES (:event, 1, 'Side')",
        event=event,
    )
    zone = await insert(
        connection,
        "seat_zones (event_id, name, pattern, options, sort_order)"
        " VALUES (:event, 'Zone', 'rows', '{}', 1)",
        event=event,
    )
    table = await insert(
        connection,
        "seat_tables (event_id, zone_id, label, sort_order, x, y)"
        " VALUES (:event, :zone, 'T1', 1, 0, 0)",
        event=event,
        zone=zone,
    )
    seats = [
        await insert(
            connection,
            "seats (event_id, table_id, label, sort_order, x, y)"
            " VALUES (:event, :table, :label, :number, 0, 0)",
            event=event,
            table=table,
            label=f"S{number}",
            number=number,
        )
        for number in (1, 2)
    ]
    invites = [
        await insert(
            connection,
            "invites (event_id, label, token_hash, created_by)"
            " VALUES (:event, 'Made-up Party', sha256(convert_to(:token, 'UTF8')), :user)",
            event=event,
            token=f"{name}-{number}",
            user=user,
        )
        for number in (1, 2)
    ]
    return MadeUpEvent(event, side, zone, table, seats, invites)


async def add_guest(connection: AsyncConnection, event: uuid.UUID, invite: uuid.UUID) -> uuid.UUID:
    guest = await connection.scalar(ADD_GUEST, {"event": event, "invite": invite})
    assert isinstance(guest, uuid.UUID)
    return guest


def sqlstate(error: pytest.ExceptionInfo[IntegrityError]) -> str | None:
    return getattr(error.value.orig, "sqlstate", None)


async def test_r1_one_seat_for_each_guest_and_one_guest_for_each_seat(
    db_engine: AsyncEngine,
) -> None:
    async with db_engine.connect() as connection:
        made = await add_event(connection, "one")
        guests = [await add_guest(connection, made.event, invite) for invite in made.invites]
        first = {"guest": guests[0], "seat": made.seats[0], "event": made.event}
        await connection.execute(ASSIGN, first)
        for clash in ({**first, "guest": guests[1]}, {**first, "seat": made.seats[1]}):
            with pytest.raises(IntegrityError) as error:
                async with connection.begin_nested():
                    await connection.execute(ASSIGN, clash)
            assert sqlstate(error) == "23505"


async def test_r4_rows_of_two_events_cannot_mix(db_engine: AsyncEngine) -> None:
    async with db_engine.connect() as connection:
        a = await add_event(connection, "one")
        b = await add_event(connection, "two")
        guest = await add_guest(connection, a.event, a.invites[0])
        zone = "seat_zones (event_id, side_id, name, pattern, options, sort_order)"
        table = "seat_tables (event_id, zone_id, label, sort_order, x, y)"
        seat = "seats (event_id, table_id, side_id, label, sort_order, x, y)"
        invite = "invites (event_id, side_id, label, token_hash, created_by)"
        mixed = [
            (f"{zone} VALUES (:a, '{b.side}', 'Z', 'rows', '{{}}', 9)", {}),
            (f"{table} VALUES (:a, '{b.zone}', 'T9', 9, 0, 0)", {}),
            (f"{seat} VALUES (:a, '{b.table}', NULL, 'S9', 9, 0, 0)", {}),
            (f"{seat} VALUES (:a, '{a.table}', '{b.side}', 'S9', 9, 0, 0)", {}),
            (f"{invite} SELECT :a, '{b.side}', 'P', sha256('x'), created_by FROM events"
             " WHERE id = :a", {}),
            (f"guests (event_id, invite_id, full_name, sort_order)"
             f" VALUES (:a, '{b.invites[0]}', 'Made-up Guest', 1)", {}),
            ("seat_assignments (guest_id, seat_id, event_id) VALUES (:guest, :seat, :a)",
             {"guest": guest, "seat": b.seats[0]}),
            ("seat_assignments (guest_id, seat_id, event_id) VALUES (:guest, :seat, :b)",
             {"guest": guest, "seat": b.seats[0], "b": b.event}),
        ]  # fmt: skip
        for sql, values in mixed:
            params = {"a": a.event, **values} if ":a" in sql else values
            with pytest.raises(IntegrityError) as error:
                async with connection.begin_nested():
                    await connection.execute(text(f"INSERT INTO {sql}"), params)
            assert sqlstate(error) == "23503", sql


async def test_r2_a_guest_cannot_be_moved_to_a_full_invite(db_engine: AsyncEngine) -> None:
    async with db_engine.connect() as connection:
        made = await add_event(connection, "one")
        guests = [await add_guest(connection, made.event, invite) for invite in made.invites]
        with pytest.raises(IntegrityError) as error:
            await connection.execute(
                text("UPDATE guests SET invite_id = :invite WHERE id = :guest"),
                {"invite": made.invites[0], "guest": guests[1]},
            )
        assert sqlstate(error) == "23514"


async def until_waiting_for_a_lock(watcher: AsyncConnection, pid: int, task: asyncio.Task) -> None:  # type: ignore[type-arg]
    """Return once the other connection waits for a lock, or has finished without waiting."""
    async with asyncio.timeout(5):
        while not task.done():
            kind = await watcher.scalar(
                text("SELECT wait_event_type FROM pg_stat_activity WHERE pid = :pid"), {"pid": pid}
            )
            await watcher.rollback()  # pg_stat_activity is fixed for a whole transaction
            if kind == "Lock":
                return
            await asyncio.sleep(0.01)


@pytest.mark.parametrize("second", ["add a guest", "lower the limit"])
async def test_r2_holds_when_two_changes_happen_at_once(
    db_engine: AsyncEngine, second: str
) -> None:
    """Neither transaction can see the other's work, so only the row lock keeps the limit."""
    async with db_engine.begin() as connection:
        made = await add_event(connection, "one")
        invite = made.invites[0]
        if second == "lower the limit":
            await connection.execute(text("UPDATE invites SET max_guests = 2"))
            await add_guest(connection, made.event, invite)

    async with (
        db_engine.connect() as one,
        db_engine.connect() as two,
        db_engine.connect() as watcher,
    ):
        await add_guest(one, made.event, invite)
        pid = await two.scalar(text("SELECT pg_backend_pid()"))
        assert pid is not None
        if second == "add a guest":
            statement, values = ADD_GUEST, {"event": made.event, "invite": invite}
        else:
            statement = text("UPDATE invites SET max_guests = 1 WHERE id = :invite")
            values = {"invite": invite}
        task = asyncio.ensure_future(two.execute(statement, values))
        await until_waiting_for_a_lock(watcher, pid, task)
        await one.commit()
        [result] = await asyncio.gather(task, return_exceptions=True)
        if not isinstance(result, BaseException):
            await two.commit()

    async with db_engine.connect() as connection:
        over = await connection.scalar(
            text(
                "SELECT count(*) FROM invites i WHERE i.max_guests <"
                " (SELECT count(*) FROM guests g WHERE g.invite_id = i.id)"
            )
        )
    assert over == 0
    assert isinstance(result, IntegrityError)
    assert getattr(result.orig, "sqlstate", None) == "23514"


async def test_r17_the_database_log_leaves_out_the_values_of_a_refused_row(
    db_engine: AsyncEngine,
) -> None:
    """By default PostgreSQL logs `Key (email)=(...) already exists` and `Failing row contains
    (...)`, with the real email and name. Only the terse setting leaves that DETAIL line out.
    """
    async with db_engine.connect() as connection:
        assert await connection.scalar(text("SHOW log_error_verbosity")) == "terse"
