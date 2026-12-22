"""Drop the time zone of each reminder: everything is shown in the owner's.

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-22
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_column("reminders", "timezone", schema="reminders")


def downgrade() -> None:
    op.add_column(
        "reminders",
        sa.Column("timezone", sa.String(64), nullable=False, server_default="Europe/London"),
        schema="reminders",
    )
    op.alter_column("reminders", "timezone", server_default=None, schema="reminders")
