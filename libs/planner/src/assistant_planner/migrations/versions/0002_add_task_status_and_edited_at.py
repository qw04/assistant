"""Give tasks a status and an edited time. Every existing task is open and unedited.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-22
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
        "tasks",
        sa.Column(
            "status",
            sa.Enum(
                "open",
                "completed",
                "cancelled",
                name="task_status",
                native_enum=False,
                create_constraint=True,
                length=16,
            ),
            server_default="open",
            nullable=False,
        ),
        schema="planner",
    )
    op.alter_column("tasks", "status", server_default=None, schema="planner")
    op.add_column(
        "tasks", sa.Column("edited_at", sa.DateTime(timezone=True), nullable=True), schema="planner"
    )


def downgrade() -> None:
    op.drop_column("tasks", "edited_at", schema="planner")
    op.drop_column("tasks", "status", schema="planner")
