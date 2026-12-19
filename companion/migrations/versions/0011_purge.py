"""purge: redacted events and the purge record

Revision ID: 0011_purge
Revises: 0010_mood_from_state_of_mind
Create Date: 2026-12-19

A purge (risks.md E5, plan M11) redacts an entry's events in place: op
``redacted``, an empty payload. One ``purge`` event records that it happened,
without what it was. Replaying the log skips both.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0011_purge"
down_revision: str | None = "0010_mood_from_state_of_mind"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SCHEMA = "companion"

OLD_OPS = "'log', 'edit', 'delete', 'review', 'unreview'"
NEW_OPS = OLD_OPS + ", 'redacted', 'purge'"


def upgrade() -> None:
    op.drop_constraint("ck_events_op", "events", schema=SCHEMA)
    op.create_check_constraint("ck_events_op", "events", f"op IN ({NEW_OPS})", schema=SCHEMA)


def downgrade() -> None:
    # A redacted event can't get its content back. As an empty delete it replays to nothing, as it does now;
    # the purge records go (they hold no content).
    op.execute(f"UPDATE {SCHEMA}.events SET op = 'delete' WHERE op = 'redacted'")
    op.execute(f"DELETE FROM {SCHEMA}.events WHERE op = 'purge'")
    op.drop_constraint("ck_events_op", "events", schema=SCHEMA)
    op.create_check_constraint("ck_events_op", "events", f"op IN ({OLD_OPS})", schema=SCHEMA)
