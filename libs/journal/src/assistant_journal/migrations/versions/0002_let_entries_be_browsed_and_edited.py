"""Give entries a kind and a text version, and index them for listing.

The gateway makes a quick task's entry id from a name (UUID version 5), which tells the
existing ones apart. A written entry whose client chose such an id would be taken for one;
editing it puts that right.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-23
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "entries",
        sa.Column(
            "kind",
            sa.Enum(
                "written",
                "quick",
                name="entry_kind",
                native_enum=False,
                create_constraint=True,
                length=16,
            ),
            server_default="written",
            nullable=False,
        ),
        schema="journal",
    )
    op.execute("UPDATE journal.entries SET kind = 'quick' WHERE substr(id::text, 15, 1) = '5'")
    op.alter_column("entries", "kind", server_default=None, schema="journal")
    op.add_column(
        "entries",
        sa.Column("text_version", sa.Integer(), server_default="1", nullable=False),
        schema="journal",
    )
    op.alter_column("entries", "text_version", server_default=None, schema="journal")
    op.alter_column("entries", "created_at", server_default=None, schema="journal")
    op.create_index(
        "ix_entries_user_created_at", "entries", ["user_id", "created_at", "id"], schema="journal"
    )


def downgrade() -> None:
    op.drop_index("ix_entries_user_created_at", "entries", schema="journal")
    op.alter_column("entries", "created_at", server_default=sa.func.now(), schema="journal")
    op.drop_column("entries", "text_version", schema="journal")
    op.drop_column("entries", "kind", schema="journal")
