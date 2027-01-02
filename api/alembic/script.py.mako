"""${message}

Revision ID: ${up_revision}
Revises: ${down_revision | comma,n}
Create Date: ${create_date}
"""

from alembic import op
${imports if imports else ""}
revision: str = "${up_revision}"
down_revision: str | None = ${'"%s"' % down_revision if down_revision else None}
branch_labels: str | None = None
depends_on: str | None = None


def run_sql(sql: str) -> None:
    op.execute("SELECT 1")  # opens the transaction first
    op.get_bind().connection.run_async(lambda conn: conn.execute(sql))


SQL = r"""
"""


def upgrade() -> None:
    run_sql(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations only go up. To fix this one, write a new migration.")
