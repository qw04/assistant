"""Create the entries table and the owners' change counters.

Revision ID: 0001
Revises:
Create Date: 2026-12-22
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "change_counters",
        sa.Column("user_id", sa.String(64), primary_key=True),
        sa.Column("last_change", sa.BigInteger(), nullable=False),
        schema="journal",
    )
    op.create_table(
        "entries",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.String(64), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("change_number", sa.BigInteger(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        schema="journal",
    )
    op.create_index(
        "ix_entries_user_change_number", "entries", ["user_id", "change_number"], schema="journal"
    )


def downgrade() -> None:
    op.drop_table("entries", schema="journal")
    op.drop_table("change_counters", schema="journal")
