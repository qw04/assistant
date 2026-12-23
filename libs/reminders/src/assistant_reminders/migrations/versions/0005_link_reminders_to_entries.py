"""Let a quick reminder name the journal entry it comes from.

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-23
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("reminders", sa.Column("entry_id", sa.Uuid(), nullable=True), schema="reminders")


def downgrade() -> None:
    op.drop_column("reminders", "entry_id", schema="reminders")
