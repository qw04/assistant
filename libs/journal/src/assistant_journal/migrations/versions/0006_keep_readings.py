"""Keep what readings of entries find, and the setting to always ask first.

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-23
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _allow_action_statuses(*values: str) -> None:
    allowed = ", ".join(f"'{value}'" for value in values)
    op.drop_constraint("action_status", "actions", schema="journal", type_="check")
    op.create_check_constraint(
        "action_status", "actions", f"status IN ({allowed})", schema="journal"
    )


def upgrade() -> None:
    _allow_action_statuses("waiting", "confirming", "confirmed", "undoing", "dismissed", "replaced")
    # Until now the owner added every action and filed every entry.
    for table, column in (
        ("entries", "filed_by_owner"),
        ("actions", "from_reading"),
        ("actions", "added_without_asking"),
    ):
        op.add_column(
            table,
            sa.Column(column, sa.Boolean(), nullable=False, server_default=sa.false()),
            schema="journal",
        )
        op.alter_column(table, column, server_default=None, schema="journal")
    op.create_check_constraint(
        "ck_actions_added",
        "actions",
        "from_reading OR NOT added_without_asking",
        schema="journal",
    )
    op.execute(
        "UPDATE journal.entries SET filed_by_owner = true"
        " WHERE id IN (SELECT entry_id FROM journal.entry_categories)"
    )
    op.create_table(
        "category_suggestions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.String(64), nullable=False),
        sa.Column("entry_id", sa.Uuid(), sa.ForeignKey("journal.entries.id"), nullable=False),
        sa.Column("name", sa.String(50), nullable=False),
        sa.Column(
            "status",
            sa.Enum(
                "waiting",
                "accepted",
                "dismissed",
                "replaced",
                name="suggestion_status",
                native_enum=False,
                create_constraint=True,
                length=16,
            ),
            nullable=False,
        ),
        sa.Column("category_id", sa.Uuid(), sa.ForeignKey("journal.categories.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("change_number", sa.BigInteger(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "(status = 'accepted') = (category_id IS NOT NULL)",
            name="ck_category_suggestions_accepted",
        ),
        schema="journal",
    )
    op.create_index(
        "ix_category_suggestions_user_change_number",
        "category_suggestions",
        ["user_id", "change_number"],
        schema="journal",
    )
    op.create_index(
        "ix_category_suggestions_entry_id", "category_suggestions", ["entry_id"], schema="journal"
    )
    op.create_table(
        "settings",
        sa.Column("user_id", sa.String(64), primary_key=True),
        sa.Column("always_ask", sa.Boolean(), nullable=False),
        sa.Column("change_number", sa.BigInteger(), nullable=False),
        schema="journal",
    )


def downgrade() -> None:
    op.drop_table("settings", schema="journal")
    op.drop_table("category_suggestions", schema="journal")
    op.drop_constraint("ck_actions_added", "actions", schema="journal", type_="check")
    op.drop_column("actions", "added_without_asking", schema="journal")
    op.drop_column("actions", "from_reading", schema="journal")
    op.drop_column("entries", "filed_by_owner", schema="journal")
    op.execute("UPDATE journal.actions SET status = 'dismissed' WHERE status = 'replaced'")
    op.execute("UPDATE journal.actions SET status = 'confirmed' WHERE status = 'undoing'")
    _allow_action_statuses("waiting", "confirming", "confirmed", "dismissed")
