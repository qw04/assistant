"""Let tasks have a deadline, an importance or no duration yet, and blocks be pinned.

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
    op.alter_column("tasks", "duration_minutes", nullable=True, schema="planner")
    op.add_column(
        "tasks", sa.Column("deadline", sa.DateTime(timezone=True), nullable=True), schema="planner"
    )
    op.add_column(
        "tasks",
        sa.Column(
            "importance",
            sa.Enum(
                "low",
                "normal",
                "high",
                name="task_importance",
                native_enum=False,
                create_constraint=True,
                length=16,
            ),
            nullable=True,
        ),
        schema="planner",
    )
    op.add_column(
        "blocks",
        sa.Column("pinned", sa.Boolean(), server_default=sa.false(), nullable=False),
        schema="planner",
    )
    op.alter_column("blocks", "pinned", server_default=None, schema="planner")


def downgrade() -> None:
    """Fails while a task has no duration, rather than make one up."""
    op.drop_column("blocks", "pinned", schema="planner")
    op.drop_column("tasks", "importance", schema="planner")
    op.drop_column("tasks", "deadline", schema="planner")
    op.alter_column("tasks", "duration_minutes", nullable=False, schema="planner")
