"""Join the training status migrations to the v0.20 chain

The training status tables were created on a branch that starts at a4dd90d4f76e. This revision joins that branch
to the v0.20 head, and drops the foreign keys of those tables to ``users`` and ``activities``: the v0.21 revisions
replace the integer ids of both by UUIDs and cannot drop a column another table still references. Revision
b3f6d1a9c247 converts the columns and puts the foreign keys back.

Revision ID: 8a1c4e7b2d90
Revises: d54bdd779392, 5d3a9e7c2b18
Create Date: 2026-11-26 19:30:00.000000

"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "8a1c4e7b2d90"
down_revision: str | Sequence[str] | None = ("d54bdd779392", "5d3a9e7c2b18")
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

FOREIGN_KEYS = (
    ("training_status_activities", "activity_id", "activities"),
    ("training_status_activities", "user_id", "users"),
    ("training_status_fatigue", "user_id", "users"),
    ("training_status_settings", "user_id", "users"),
)


def upgrade() -> None:
    for table, column, _parent in FOREIGN_KEYS:
        op.execute(f"ALTER TABLE {table} DROP CONSTRAINT IF EXISTS {table}_{column}_fkey")


def downgrade() -> None:
    for table, column, parent in FOREIGN_KEYS:
        op.create_foreign_key(f"{table}_{column}_fkey", table, parent, [column], ["id"], ondelete="CASCADE")
