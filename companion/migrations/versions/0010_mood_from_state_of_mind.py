"""mood_entries without payload_id; drop the raw-archive cursor

Revision ID: 0010_mood_from_state_of_mind
Revises: 0009_earlier_insights
Create Date: 2026-12-08

State of Mind is now copied from HealthLog's parsed ``state_of_mind`` table
instead of the raw payload archive, so the Companion no longer reads
``raw_ingest.payload`` (bootstrap.sql stops granting it). The payload id each
entry came from and the cursor over the archive have no meaning any more.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0010_mood_from_state_of_mind"
down_revision: str | None = "0009_earlier_insights"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SCHEMA = "companion"


def upgrade() -> None:
    op.drop_column("mood_entries", "payload_id", schema=SCHEMA)
    op.execute("DELETE FROM companion.settings WHERE key = 'state_of_mind_cursor'")


def downgrade() -> None:
    # Unknown for existing rows; 0 makes the old reader start over, which its upsert tolerates.
    op.add_column(
        "mood_entries",
        sa.Column("payload_id", sa.BigInteger(), nullable=False, server_default="0"),
        schema=SCHEMA,
    )
