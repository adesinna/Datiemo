"""R6 and R7 in the database: the invite_places view and seat_shortfall()."""

import random
import uuid
from dataclasses import dataclass, field

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

HUSBAND, WIFE, SHARED = "husband", "wife", None
Side = str | None


@dataclass
class Room:
    """A made-up event, built straight in the database."""

    connection: AsyncConnection
    user: uuid.UUID
    event: uuid.UUID
    sides: dict[Side, uuid.UUID | None]
    count: int = 0
    free: dict[Side, list[uuid.UUID]] = field(default_factory=dict)

    async def insert(self, table: str, **values: object) -> uuid.UUID:
        names = ", ".join(values)
        slots = ", ".join(f":{name}" for name in values)
        new_id = await self.connection.scalar(
            text(f"INSERT INTO {table} ({names}) VALUES ({slots}) RETURNING id"), values
        )
        assert isinstance(new_id, uuid.UUID)
        return new_id

    def next(self) -> int:
        self.count += 1
        return self.count

    async def add_seats(self, side: Side, number: int, host_only: bool = False) -> None:
        order = self.next()
        zone = await self.connection.scalar(
            text(
                "INSERT INTO seat_zones"
                " (event_id, side_id, name, pattern, options, host_only, sort_order)"
                " VALUES (:event, :side, 'Zone', 'rows', '{}', :host_only, :n) RETURNING id"
            ),
            {"event": self.event, "side": self.sides[side], "host_only": host_only, "n": order},
        )
        table = await self.insert(
            "seat_tables",
            event_id=self.event,
            zone_id=zone,
            label=f"T{order}",
            sort_order=order,
            x=0,
            y=0,
        )
        for n in range(number):
            seat = await self.insert(
                "seats",
                event_id=self.event,
                table_id=table,
                side_id=self.sides[side],
                label=f"T{order}-{n}",
                sort_order=n,
                x=0,
                y=0,
            )
            self.free.setdefault(side, []).append(seat)

    async def invite(
        self, side: Side, places: int, status: str = "accepted", revoked: bool = False
    ) -> uuid.UUID:
        invite = await self.insert(
            "invites",
            event_id=self.event,
            side_id=self.sides[side],
            label="Made-up Party",
            max_guests=places,
            status=status,
            token_hash=random.randbytes(32),
            created_by=self.user,
        )
        if revoked:
            await self.connection.execute(
                text("UPDATE invites SET revoked_at = now() WHERE id = :id"), {"id": invite}
            )
        return invite

    async def seat(self, invite: uuid.UUID, on: Side, number: int) -> None:
        """Add guests to the invite and give them seats."""
        for _ in range(number):
            guest = await self.insert(
                "guests",
                event_id=self.event,
                invite_id=invite,
                full_name="Made-up Guest",
                sort_order=self.next(),
            )
            await self.connection.execute(
                text(
                    "INSERT INTO seat_assignments (guest_id, seat_id, event_id) VALUES (:g,:s,:e)"
                ),
                {"g": guest, "s": self.free[on].pop(), "e": self.event},
            )

    async def shortfall(self) -> int:
        value = await self.connection.scalar(
            text("SELECT seat_shortfall(:event)"), {"event": self.event}
        )
        assert isinstance(value, int)
        return value


async def make_room(connection: AsyncConnection, with_sides: bool = True) -> Room:
    user = await connection.scalar(
        text(
            "INSERT INTO users (email, full_name, password_hash)"
            " VALUES (:email, 'Made-up Host', 'x') RETURNING id"
        ),
        {"email": f"{uuid.uuid4().hex}@example.test"},
    )
    event = await connection.scalar(
        text(
            "INSERT INTO events (name, type, starts_at, timezone, rsvp_deadline, created_by)"
            " VALUES ('Made-up Event', 'wedding', now() + interval '2 days', 'UTC', now(), :user)"
            " RETURNING id"
        ),
        {"user": user},
    )
    assert user and event
    room = Room(connection, user, event, {SHARED: None})
    if with_sides:
        for position, side in enumerate((HUSBAND, WIFE), start=1):
            room.sides[side] = await room.insert(
                "event_sides", event_id=event, position=position, label=side
            )
    return room


async def plan_example(connection: AsyncConnection) -> Room:
    """PLAN.md section 1.4: 10 husband, 10 wife and 5 shared seats."""
    room = await make_room(connection)
    await room.add_seats(HUSBAND, 10)
    await room.add_seats(WIFE, 10)
    await room.add_seats(SHARED, 5)
    return room


async def test_the_example_in_the_plan(db_engine: AsyncEngine) -> None:
    async with db_engine.connect() as connection:
        room = await plan_example(connection)
        husband = await room.invite(HUSBAND, 12)
        await room.invite(WIFE, 13)
        assert await room.shortfall() == 0

        await room.seat(husband, on=SHARED, number=2)
        assert await room.shortfall() == 0

        # A third one takes a shared seat that a wife guest needs.
        await room.seat(husband, on=SHARED, number=1)
        assert await room.shortfall() == 1
        await room.seat(husband, on=SHARED, number=2)
        assert await room.shortfall() == 3


async def test_free_seats_on_one_side_do_not_help_the_other(db_engine: AsyncEngine) -> None:
    async with db_engine.connect() as connection:
        room = await plan_example(connection)
        await room.invite(WIFE, 16)
        assert await room.shortfall() == 1


async def test_an_event_with_no_sides(db_engine: AsyncEngine) -> None:
    async with db_engine.connect() as connection:
        room = await make_room(connection, with_sides=False)
        assert await room.shortfall() == 0
        await room.add_seats(SHARED, 4)
        await room.invite(SHARED, 4)
        assert await room.shortfall() == 0
        await room.invite(SHARED, 1)
        assert await room.shortfall() == 1


async def test_host_only_seats_count(db_engine: AsyncEngine) -> None:
    async with db_engine.connect() as connection:
        room = await make_room(connection)
        await room.add_seats(WIFE, 3, host_only=True)
        await room.invite(WIFE, 3)
        assert await room.shortfall() == 0


async def test_another_event_changes_nothing(db_engine: AsyncEngine) -> None:
    async with db_engine.connect() as connection:
        room = await make_room(connection)
        await room.invite(WIFE, 2)
        other = await make_room(connection)
        await other.add_seats(WIFE, 50)
        assert await room.shortfall() == 2


@pytest.mark.parametrize(
    ("status", "revoked", "places"),
    [
        ("accepted", False, 3),
        ("accepted", True, 3),
        ("pending", False, 3),
        ("pending", True, 0),
        ("declined", False, 0),
        ("no_reply", False, 0),
    ],
)
async def test_which_invites_use_places(
    db_engine: AsyncEngine, status: str, revoked: bool, places: int
) -> None:
    async with db_engine.connect() as connection:
        room = await make_room(connection)
        await room.invite(HUSBAND, 3, status=status, revoked=revoked)
        assert await room.shortfall() == places


def everyone_fits(waiting: list[Side], free: list[Side]) -> bool:
    """Seat people one by one, moving earlier ones when needed (bipartite matching).

    It shares nothing with the SQL, which only counts.
    """
    taken_by: dict[int, int] = {}

    def place(person: int, tried: set[int]) -> bool:
        for seat, side in enumerate(free):
            if seat in tried or side not in (SHARED, waiting[person]):
                continue
            tried.add(seat)
            if seat not in taken_by or place(taken_by[seat], tried):
                taken_by[seat] = person
                return True
        return False

    return all(place(person, set()) for person in range(len(waiting)))


async def test_random_rooms_agree_with_really_seating_everyone(db_engine: AsyncEngine) -> None:
    rng = random.Random(2027)
    results = {True: 0, False: 0}
    async with db_engine.connect() as connection:
        for number in range(80):
            room = await make_room(connection)
            for side in (HUSBAND, WIFE, SHARED):
                await room.add_seats(side, rng.randint(0, 5))
            waiting: list[Side] = []
            for side in (HUSBAND, WIFE):
                for _ in range(rng.randint(0, 2)):
                    places = rng.randint(1, 4)
                    invite = await room.invite(side, places)
                    for _ in range(rng.randint(0, places)):
                        choices = [s for s in (side, SHARED) if room.free.get(s)]
                        if not choices:
                            break
                        await room.seat(invite, on=rng.choice(choices), number=1)
                        places -= 1
                    waiting += [side] * places
            free = [side for side, seats in room.free.items() for _ in seats]
            fits = everyone_fits(waiting, free)
            results[fits] += 1
            assert (await room.shortfall() <= 0) == fits, f"room {number}: {waiting=} {free=}"
    # Both answers must really come up, or this proves nothing.
    assert min(results.values()) >= 15, results
