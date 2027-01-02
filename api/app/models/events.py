import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, ForeignKey, Index, SmallInteger, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, CreatedAt, UuidPk


class Event(Base):
    __tablename__ = "events"
    __table_args__ = (
        CheckConstraint("length(btrim(name)) BETWEEN 1 AND 120", name="events_name_check"),
        CheckConstraint("type IN ('wedding', 'birthday', 'other')", name="events_type_check"),
        CheckConstraint("seats_total BETWEEN 0 AND 2000", name="events_seats_total_check"),
        CheckConstraint("rsvp_deadline <= starts_at", name="events_check"),
    )

    id: Mapped[UuidPk]
    name: Mapped[str]
    type: Mapped[str]
    starts_at: Mapped[datetime]
    timezone: Mapped[str]
    venue_name: Mapped[str] = mapped_column(server_default=text("''"))
    venue_address: Mapped[str] = mapped_column(server_default=text("''"))
    rsvp_deadline: Mapped[datetime]
    seats_total: Mapped[int] = mapped_column(server_default=text("0"))
    seating_version: Mapped[int] = mapped_column(server_default=text("0"))
    archived_at: Mapped[datetime | None]
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[CreatedAt]


class EventMember(Base):
    __tablename__ = "event_members"
    __table_args__ = (
        CheckConstraint("role IN ('host', 'door')", name="event_members_role_check"),
        Index("event_members_user_idx", "user_id"),
    )

    event_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("events.id"), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), primary_key=True)
    role: Mapped[str]
    created_at: Mapped[CreatedAt]


class EventSide(Base):
    """No rows means the event has no sides."""

    __tablename__ = "event_sides"
    __table_args__ = (
        CheckConstraint("position IN (1, 2)", name="event_sides_position_check"),
        CheckConstraint("length(btrim(label)) BETWEEN 1 AND 40", name="event_sides_label_check"),
        CheckConstraint("planned_seats >= 0", name="event_sides_planned_seats_check"),
        UniqueConstraint("event_id", "position"),
        UniqueConstraint("id", "event_id"),
    )

    id: Mapped[UuidPk]
    event_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("events.id"))
    position: Mapped[int] = mapped_column(SmallInteger)
    label: Mapped[str]
    planned_seats: Mapped[int] = mapped_column(server_default=text("0"))
