import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    REAL,
    CheckConstraint,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, UuidPk


class SeatZone(Base):
    """One area of the room with one pattern. An empty side_id means shared."""

    __tablename__ = "seat_zones"
    __table_args__ = (
        CheckConstraint("length(btrim(name)) BETWEEN 1 AND 60", name="seat_zones_name_check"),
        CheckConstraint(
            "pattern IN ('round', 'rows', 'long', 'high')", name="seat_zones_pattern_check"
        ),
        UniqueConstraint("id", "event_id"),
        UniqueConstraint("event_id", "sort_order"),
        ForeignKeyConstraint(["side_id", "event_id"], ["event_sides.id", "event_sides.event_id"]),
    )

    id: Mapped[UuidPk]
    event_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("events.id"))
    side_id: Mapped[uuid.UUID | None]
    name: Mapped[str]
    pattern: Mapped[str]
    options: Mapped[dict[str, Any]]
    host_only: Mapped[bool] = mapped_column(server_default=text("false"))
    sort_order: Mapped[int]


class SeatTable(Base):
    """One table, or one airplane row."""

    __tablename__ = "seat_tables"
    __table_args__ = (
        UniqueConstraint("id", "event_id"),
        UniqueConstraint("event_id", "label"),
        ForeignKeyConstraint(
            ["zone_id", "event_id"],
            ["seat_zones.id", "seat_zones.event_id"],
            ondelete="CASCADE",
        ),
        Index("seat_tables_zone_idx", "zone_id"),
    )

    id: Mapped[UuidPk]
    event_id: Mapped[uuid.UUID]
    zone_id: Mapped[uuid.UUID]
    label: Mapped[str]
    sort_order: Mapped[int]
    x: Mapped[float] = mapped_column(REAL)
    y: Mapped[float] = mapped_column(REAL)


class Seat(Base):
    __tablename__ = "seats"
    __table_args__ = (
        UniqueConstraint("id", "event_id"),
        UniqueConstraint("event_id", "label"),
        UniqueConstraint("table_id", "sort_order"),
        ForeignKeyConstraint(
            ["table_id", "event_id"],
            ["seat_tables.id", "seat_tables.event_id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(["side_id", "event_id"], ["event_sides.id", "event_sides.event_id"]),
    )

    id: Mapped[UuidPk]
    event_id: Mapped[uuid.UUID]
    table_id: Mapped[uuid.UUID]
    side_id: Mapped[uuid.UUID | None]
    label: Mapped[str]
    sort_order: Mapped[int]
    x: Mapped[float] = mapped_column(REAL)
    y: Mapped[float] = mapped_column(REAL)


class SeatAssignment(Base):
    """R1: one seat for each guest, and one guest for each seat."""

    __tablename__ = "seat_assignments"
    __table_args__ = (
        ForeignKeyConstraint(
            ["guest_id", "event_id"], ["guests.id", "guests.event_id"], ondelete="CASCADE"
        ),
        ForeignKeyConstraint(["seat_id", "event_id"], ["seats.id", "seats.event_id"]),
        Index("seat_assignments_event_idx", "event_id"),
    )

    guest_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    seat_id: Mapped[uuid.UUID] = mapped_column(unique=True)
    event_id: Mapped[uuid.UUID]
    assigned_at: Mapped[datetime] = mapped_column(server_default=text("now()"))
