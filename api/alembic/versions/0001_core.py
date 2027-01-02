"""The core tables: users, events, seats, invites, guests, limits and the audit log

Revision ID: 0001
Revises:
Create Date: 2027-01-01
"""

from alembic import op

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | None = None
depends_on: str | None = None


def run_sql(sql: str) -> None:
    op.execute("SELECT 1")  # opens the transaction first
    op.get_bind().connection.run_async(lambda conn: conn.execute(sql))


# Copied from PLAN.md section 6.2. Do not edit: write a new migration instead.
SQL = r"""
CREATE TABLE users (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  email         text NOT NULL UNIQUE CHECK (email = lower(email)),
  full_name     text NOT NULL CHECK (length(btrim(full_name)) BETWEEN 1 AND 120),
  password_hash text NOT NULL,
  disabled_at   timestamptz,
  created_at    timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE sessions (
  token_hash bytea PRIMARY KEY CHECK (octet_length(token_hash) = 32),
  user_id    uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  created_at timestamptz NOT NULL DEFAULT now(),
  expires_at timestamptz NOT NULL
);
CREATE INDEX sessions_user_idx ON sessions(user_id);

CREATE TABLE events (
  id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  name            text NOT NULL CHECK (length(btrim(name)) BETWEEN 1 AND 120),
  type            text NOT NULL CHECK (type IN ('wedding', 'birthday', 'other')),
  starts_at       timestamptz NOT NULL,
  timezone        text NOT NULL,
  venue_name      text NOT NULL DEFAULT '',
  venue_address   text NOT NULL DEFAULT '',
  rsvp_deadline   timestamptz NOT NULL,
  seats_total     integer NOT NULL DEFAULT 0 CHECK (seats_total BETWEEN 0 AND 2000),
  seating_version integer NOT NULL DEFAULT 0,
  archived_at     timestamptz,
  created_by      uuid NOT NULL REFERENCES users(id),
  created_at      timestamptz NOT NULL DEFAULT now(),
  CHECK (rsvp_deadline <= starts_at)
);

CREATE TABLE event_members (
  event_id   uuid NOT NULL REFERENCES events(id),
  user_id    uuid NOT NULL REFERENCES users(id),
  role       text NOT NULL CHECK (role IN ('host', 'door')),
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (event_id, user_id)
);
CREATE INDEX event_members_user_idx ON event_members(user_id);

-- No rows means the event has no sides.
CREATE TABLE event_sides (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  event_id      uuid NOT NULL REFERENCES events(id),
  position      smallint NOT NULL CHECK (position IN (1, 2)),
  label         text NOT NULL CHECK (length(btrim(label)) BETWEEN 1 AND 40),
  planned_seats integer NOT NULL DEFAULT 0 CHECK (planned_seats >= 0),
  UNIQUE (event_id, position),
  UNIQUE (id, event_id)
);

-- A zone is one area of the room with one pattern. side_id NULL means shared.
CREATE TABLE seat_zones (
  id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  event_id   uuid NOT NULL REFERENCES events(id),
  side_id    uuid,
  name       text NOT NULL CHECK (length(btrim(name)) BETWEEN 1 AND 60),
  pattern    text NOT NULL CHECK (pattern IN ('round', 'rows', 'long', 'high')),
  options    jsonb NOT NULL,
  host_only  boolean NOT NULL DEFAULT false,
  sort_order integer NOT NULL,
  UNIQUE (id, event_id),
  UNIQUE (event_id, sort_order),
  FOREIGN KEY (side_id, event_id) REFERENCES event_sides(id, event_id)
);

-- One table, or one airplane row.
CREATE TABLE seat_tables (
  id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  event_id   uuid NOT NULL,
  zone_id    uuid NOT NULL,
  label      text NOT NULL,
  sort_order integer NOT NULL,
  x          real NOT NULL,
  y          real NOT NULL,
  UNIQUE (id, event_id),
  UNIQUE (event_id, label),
  FOREIGN KEY (zone_id, event_id) REFERENCES seat_zones(id, event_id) ON DELETE CASCADE
);
CREATE INDEX seat_tables_zone_idx ON seat_tables(zone_id);

CREATE TABLE seats (
  id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  event_id   uuid NOT NULL,
  table_id   uuid NOT NULL,
  side_id    uuid,
  label      text NOT NULL,
  sort_order integer NOT NULL,
  x          real NOT NULL,
  y          real NOT NULL,
  UNIQUE (id, event_id),
  UNIQUE (event_id, label),
  UNIQUE (table_id, sort_order),
  FOREIGN KEY (table_id, event_id) REFERENCES seat_tables(id, event_id) ON DELETE CASCADE,
  FOREIGN KEY (side_id, event_id) REFERENCES event_sides(id, event_id)
);

CREATE TABLE invites (
  id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  event_id        uuid NOT NULL REFERENCES events(id),
  side_id         uuid,
  label           text NOT NULL CHECK (length(btrim(label)) BETWEEN 1 AND 120),
  max_guests      integer NOT NULL DEFAULT 1 CHECK (max_guests BETWEEN 1 AND 500),
  status          text NOT NULL DEFAULT 'pending'
                  CHECK (status IN ('pending', 'accepted', 'declined', 'no_reply')),
  contact_email   text CHECK (contact_email = lower(contact_email)),
  link_version    integer NOT NULL DEFAULT 1,
  token_hash      bytea NOT NULL UNIQUE CHECK (octet_length(token_hash) = 32),
  rsvp_version    integer NOT NULL DEFAULT 0,
  shared_at       timestamptz,
  first_opened_at timestamptz,
  responded_at    timestamptz,
  revoked_at      timestamptz,
  created_by      uuid NOT NULL REFERENCES users(id),
  created_at      timestamptz NOT NULL DEFAULT now(),
  UNIQUE (id, event_id),
  FOREIGN KEY (side_id, event_id) REFERENCES event_sides(id, event_id)
);
CREATE INDEX invites_event_idx ON invites(event_id);

CREATE TABLE guests (
  id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  event_id   uuid NOT NULL,
  invite_id  uuid NOT NULL,
  full_name  text NOT NULL CHECK (length(btrim(full_name)) BETWEEN 1 AND 120),
  sort_order integer NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (id, event_id),
  FOREIGN KEY (invite_id, event_id) REFERENCES invites(id, event_id)
);
CREATE INDEX guests_invite_idx ON guests(invite_id);
CREATE INDEX guests_event_idx ON guests(event_id);

-- R1
CREATE TABLE seat_assignments (
  guest_id    uuid PRIMARY KEY,
  seat_id     uuid NOT NULL UNIQUE,
  event_id    uuid NOT NULL,
  assigned_at timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (guest_id, event_id) REFERENCES guests(id, event_id) ON DELETE CASCADE,
  FOREIGN KEY (seat_id, event_id) REFERENCES seats(id, event_id)
);
CREATE INDEX seat_assignments_event_idx ON seat_assignments(event_id);

CREATE TABLE rate_limits (
  key          text NOT NULL,
  window_start timestamptz NOT NULL,
  hits         integer NOT NULL DEFAULT 1,
  PRIMARY KEY (key, window_start)
);

-- R17: never put names, emails, tokens or notes in details.
CREATE TABLE audit_log (
  id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  event_id        uuid REFERENCES events(id),
  actor_user_id   uuid REFERENCES users(id),
  actor_invite_id uuid REFERENCES invites(id),
  action          text NOT NULL,
  target_id       uuid,
  details         jsonb NOT NULL DEFAULT '{}',
  created_at      timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX audit_log_event_idx ON audit_log(event_id, created_at DESC);

-- R2, when guests are added
CREATE FUNCTION check_guest_limit() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
  allowed integer;
  used    integer;
BEGIN
  SELECT max_guests INTO allowed FROM invites
   WHERE id = NEW.invite_id FOR NO KEY UPDATE;
  SELECT count(*) INTO used FROM guests WHERE invite_id = NEW.invite_id;
  IF used > allowed THEN
    RAISE EXCEPTION 'guest limit reached'
      USING ERRCODE = 'check_violation', CONSTRAINT = 'guests_within_limit';
  END IF;
  RETURN NULL;
END $$;

CREATE TRIGGER guests_within_limit
AFTER INSERT OR UPDATE OF invite_id ON guests
FOR EACH ROW EXECUTE FUNCTION check_guest_limit();

-- R2, when the host lowers the number
CREATE FUNCTION check_max_guests() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF NEW.max_guests < (SELECT count(*) FROM guests WHERE invite_id = NEW.id) THEN
    RAISE EXCEPTION 'max_guests is below the guests already added'
      USING ERRCODE = 'check_violation', CONSTRAINT = 'max_guests_not_below_used';
  END IF;
  RETURN NEW;
END $$;

CREATE TRIGGER max_guests_not_below_used
BEFORE UPDATE OF max_guests ON invites
FOR EACH ROW EXECUTE FUNCTION check_max_guests();

-- R6
CREATE VIEW invite_places AS
SELECT id AS invite_id, event_id, side_id, max_guests AS places
FROM invites
WHERE status = 'accepted'
   OR (status = 'pending' AND revoked_at IS NULL);

-- R7. 0 or less is fine. More than 0 means someone could end up with no seat.
CREATE FUNCTION seat_shortfall(p_event uuid) RETURNS bigint LANGUAGE sql STABLE AS $$
  WITH seated AS (
    SELECT g.invite_id, count(*) AS n
    FROM guests g JOIN seat_assignments a ON a.guest_id = g.id
    WHERE g.event_id = p_event
    GROUP BY g.invite_id
  ), waiting AS (
    SELECT p.side_id, sum(p.places - COALESCE(s.n, 0)) AS n
    FROM invite_places p LEFT JOIN seated s ON s.invite_id = p.invite_id
    WHERE p.event_id = p_event
    GROUP BY p.side_id
  ), free AS (
    SELECT s.side_id, count(*) AS n
    FROM seats s
    WHERE s.event_id = p_event
      AND NOT EXISTS (SELECT 1 FROM seat_assignments a WHERE a.seat_id = s.id)
    GROUP BY s.side_id
  )
  SELECT (COALESCE(sum(GREATEST(w.n - COALESCE(f.n, 0), 0)), 0)
          - COALESCE((SELECT n FROM free WHERE side_id IS NULL), 0))::bigint
  FROM waiting w LEFT JOIN free f ON f.side_id = w.side_id
$$;
"""


def upgrade() -> None:
    run_sql(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations only go up. To fix this one, write a new migration.")
