"""Create the owner's categories and which entries are in them.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-23
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "categories",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.String(64), nullable=False),
        sa.Column("name", sa.String(50), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("edited_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("change_number", sa.BigInteger(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        schema="journal",
    )
    op.create_index(
        "ix_categories_user_change_number",
        "categories",
        ["user_id", "change_number"],
        schema="journal",
    )
    op.create_table(
        "entry_categories",
        sa.Column("entry_id", sa.Uuid(), sa.ForeignKey("journal.entries.id"), primary_key=True),
        sa.Column(
            "category_id", sa.Uuid(), sa.ForeignKey("journal.categories.id"), primary_key=True
        ),
        schema="journal",
    )
    op.create_index(
        "ix_entry_categories_category_id", "entry_categories", ["category_id"], schema="journal"
    )


def downgrade() -> None:
    op.drop_table("entry_categories", schema="journal")
    op.drop_table("categories", schema="journal")
