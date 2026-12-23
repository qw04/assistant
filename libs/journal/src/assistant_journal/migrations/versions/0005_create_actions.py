"""Create the possible actions found in entries.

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


def _text_enum(name: str, *values: str) -> sa.Enum:
    return sa.Enum(*values, name=name, native_enum=False, create_constraint=True, length=16)


def upgrade() -> None:
    op.create_table(
        "actions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.String(64), nullable=False),
        sa.Column("entry_id", sa.Uuid(), sa.ForeignKey("journal.entries.id"), nullable=False),
        sa.Column("sentence", sa.Text(), nullable=False),
        sa.Column(
            "status",
            _text_enum("action_status", "waiting", "confirming", "confirmed", "dismissed"),
            nullable=False,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("kind", _text_enum("action_kind", "task", "reminder"), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("duration_minutes", sa.Integer(), nullable=True),
        sa.Column("deadline", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "importance", _text_enum("action_importance", "low", "normal", "high"), nullable=True
        ),
        sa.Column("activity", sa.String(100), nullable=True),
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("change_number", sa.BigInteger(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("(kind = 'reminder') = (due_at IS NOT NULL)", name="ck_actions_due_at"),
        schema="journal",
    )
    op.create_index(
        "ix_actions_user_change_number", "actions", ["user_id", "change_number"], schema="journal"
    )
    op.create_index("ix_actions_entry_id", "actions", ["entry_id"], schema="journal")


def downgrade() -> None:
    op.drop_table("actions", schema="journal")
