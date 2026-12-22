"""Let a reminder name the planner's block it announces, at most one reminder per block.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-22
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("reminders", sa.Column("block_id", sa.Uuid(), nullable=True), schema="reminders")
    op.create_unique_constraint(
        "uq_reminders_user_block", "reminders", ["user_id", "block_id"], schema="reminders"
    )


def downgrade() -> None:
    op.drop_constraint("uq_reminders_user_block", "reminders", schema="reminders")
    op.drop_column("reminders", "block_id", schema="reminders")
