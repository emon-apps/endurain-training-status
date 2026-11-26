"""96: training status tables follow the UUID ids of users and activities

``user_id`` and ``activity_id`` of the training status tables become ``uuid`` values, read from
``uuid_migration_ids`` where revisions 14 and 15 recorded the old and new id of every activity and user. The
indexes, the unique constraint and the foreign keys (``ON DELETE CASCADE``) come back under the same names.
A row whose user or activity is unknown is deleted: the analysis is rebuilt from the activity anyway.
The ``id`` of the three tables becomes a random ``uuid`` like every other primary key; nothing references it.

The revision is irreversible.

Revision ID: b3f6d1a9c247
Revises: e95a7c1d4b36
Create Date: 2026-11-26 19:35:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from migrations import uuid_conversion

# revision identifiers, used by Alembic.
revision: str = "b3f6d1a9c247"
down_revision: str | None = "e95a7c1d4b36"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# table, column, parent, comment
REFERENCES = (
    ("training_status_activities", "activity_id", "activities", "Activity the analysis belongs to"),
    ("training_status_activities", "user_id", "users", "User ID that the analysis belongs"),
    ("training_status_fatigue", "user_id", "users", "User ID that the rating belongs"),
    ("training_status_settings", "user_id", "users", "User ID that the settings belong"),
)


def upgrade() -> None:
    bind = op.get_bind()
    has_map = bind.execute(sa.text("SELECT to_regclass('uuid_migration_ids') IS NOT NULL")).scalar_one()
    for table, column, parent, _comment in REFERENCES:
        # table and column names are the constants above
        rows = sa.table(table, sa.column(column), sa.column(f"new_{column}"))
        if not has_map and bind.execute(sa.select(sa.exists(sa.select(sa.literal(1)).select_from(rows)))).scalar_one():
            raise RuntimeError(
                f"{table} holds rows but uuid_migration_ids is gone: restore the backup and upgrade again."
            )
        op.add_column(table, sa.Column(f"new_{column}", sa.Uuid(), nullable=True))
        if has_map:
            recorded = sa.table("uuid_migration_ids", sa.column("table_name"), sa.column("old_id"), sa.column("new_id"))
            op.execute(
                sa.update(rows)
                .values({f"new_{column}": recorded.c.new_id})
                .where(recorded.c.table_name == parent, recorded.c.old_id == rows.c[column])
            )
        op.execute(sa.delete(rows).where(rows.c[f"new_{column}"].is_(None)))
    for table, column, parent, comment in REFERENCES:
        op.drop_column(table, column)
        op.alter_column(table, f"new_{column}", new_column_name=column)
        op.alter_column(table, column, existing_type=sa.Uuid(), nullable=False, comment=comment)
        op.create_foreign_key(f"{table}_{column}_fkey", table, parent, [column], ["id"], ondelete="CASCADE")
    for table in dict.fromkeys(reference[0] for reference in REFERENCES):
        uuid_conversion.give_uuid_primary_key(table)
    op.create_index(
        "ix_training_status_activities_activity_id", "training_status_activities", ["activity_id"], unique=True
    )
    op.create_index("ix_training_status_activities_user_id", "training_status_activities", ["user_id"])
    op.create_index("ix_training_status_fatigue_user_id", "training_status_fatigue", ["user_id"])
    op.create_unique_constraint("uq_training_status_fatigue_user_date", "training_status_fatigue", ["user_id", "date"])
    op.create_index("ix_training_status_settings_user_id", "training_status_settings", ["user_id"], unique=True)


def downgrade() -> None:
    raise NotImplementedError("Revision 96 cannot be reversed: restore the database from the backup taken before.")
