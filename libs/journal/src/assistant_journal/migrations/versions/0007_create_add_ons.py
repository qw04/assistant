"""Create the values that add-ons give entries, and which add-ons are turned off.

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-23
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "add_on_values",
        sa.Column("entry_id", sa.Uuid(), sa.ForeignKey("journal.entries.id"), primary_key=True),
        sa.Column("add_on", sa.String(50), primary_key=True),
        sa.Column("user_id", sa.String(64), nullable=False),
        sa.Column("value", JSONB(), nullable=False),
        sa.Column("change_number", sa.BigInteger(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        schema="journal",
    )
    op.create_index(
        "ix_add_on_values_user_change_number",
        "add_on_values",
        ["user_id", "change_number"],
        schema="journal",
    )
    op.create_table(
        "add_on_switches",
        sa.Column("user_id", sa.String(64), primary_key=True),
        sa.Column("add_on", sa.String(50), primary_key=True),
        sa.Column("is_on", sa.Boolean(), nullable=False),
        sa.Column("change_number", sa.BigInteger(), nullable=False),
        schema="journal",
    )


def downgrade() -> None:
    op.drop_table("add_on_switches", schema="journal")
    op.drop_table("add_on_values", schema="journal")
