"""Remember the page that a sign-in leads back to.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-24
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Attempts last ten minutes. Whoever is at Google right now has to start again.
    op.execute("DELETE FROM accounts.google_attempts")
    op.add_column(
        "google_attempts", sa.Column("leads_to", sa.String(500), nullable=False), schema="accounts"
    )


def downgrade() -> None:
    op.drop_column("google_attempts", "leads_to", schema="accounts")
