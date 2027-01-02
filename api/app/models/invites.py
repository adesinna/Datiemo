import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, CreatedAt, UuidPk


class Invite(Base):
    __tablename__ = "invites"
    __table_args__ = (
        CheckConstraint("length(btrim(label)) BETWEEN 1 AND 120", name="invites_label_check"),
        CheckConstraint("max_guests BETWEEN 1 AND 500", name="invites_max_guests_check"),
        CheckConstraint(
            "status IN ('pending', 'accepted', 'declined', 'no_reply')",
            name="invites_status_check",
        ),
        CheckConstraint("contact_email = lower(contact_email)", name="invites_contact_email_check"),
        CheckConstraint("octet_length(token_hash) = 32", name="invites_token_hash_check"),
        UniqueConstraint("id", "event_id"),
        ForeignKeyConstraint(["side_id", "event_id"], ["event_sides.id", "event_sides.event_id"]),
        Index("invites_event_idx", "event_id"),
    )

    id: Mapped[UuidPk]
    event_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("events.id"))
    side_id: Mapped[uuid.UUID | None]
    label: Mapped[str]
    max_guests: Mapped[int] = mapped_column(server_default=text("1"))
    status: Mapped[str] = mapped_column(server_default=text("'pending'"))
    contact_email: Mapped[str | None]
    link_version: Mapped[int] = mapped_column(server_default=text("1"))
    token_hash: Mapped[bytes] = mapped_column(unique=True)
    rsvp_version: Mapped[int] = mapped_column(server_default=text("0"))
    shared_at: Mapped[datetime | None]
    first_opened_at: Mapped[datetime | None]
    responded_at: Mapped[datetime | None]
    revoked_at: Mapped[datetime | None]
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[CreatedAt]


class Guest(Base):
    """A database trigger stops an invite from having more guests than max_guests (R2)."""

    __tablename__ = "guests"
    __table_args__ = (
        CheckConstraint(
            "length(btrim(full_name)) BETWEEN 1 AND 120", name="guests_full_name_check"
        ),
        UniqueConstraint("id", "event_id"),
        ForeignKeyConstraint(["invite_id", "event_id"], ["invites.id", "invites.event_id"]),
        Index("guests_invite_idx", "invite_id"),
        Index("guests_event_idx", "event_id"),
    )

    id: Mapped[UuidPk]
    event_id: Mapped[uuid.UUID]
    invite_id: Mapped[uuid.UUID]
    full_name: Mapped[str]
    sort_order: Mapped[int]
    created_at: Mapped[CreatedAt]
