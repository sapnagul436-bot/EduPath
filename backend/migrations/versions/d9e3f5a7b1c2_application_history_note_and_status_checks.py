"""application tracking: history note + database-level status validation

Adds ``application_status_history.note`` (nullable) and CHECK constraints so that an invalid status can never be
stored, whatever code path writes it. Additive and reversible; no data is changed or removed.

Revision ID: d9e3f5a7b1c2
Revises: c8d2e4f6a7b9
"""
import sqlalchemy as sa
from alembic import op

revision = "d9e3f5a7b1c2"
down_revision = "c8d2e4f6a7b9"
branch_labels = None
depends_on = None

STATUSES = ("interested", "planning_to_apply", "applied", "under_review", "accepted", "rejected")
_IN = ", ".join(f"'{s}'" for s in STATUSES)


def upgrade():
    with op.batch_alter_table("application_trackers") as batch:
        batch.create_check_constraint("ck_tracker_status", f"status IN ({_IN})")
    with op.batch_alter_table("application_status_history") as batch:
        batch.add_column(sa.Column("note", sa.Text(), nullable=True))
        batch.create_check_constraint("ck_apphist_to_status", f"to_status IN ({_IN})")
        batch.create_check_constraint("ck_apphist_from_status", f"from_status IS NULL OR from_status IN ({_IN})")


def downgrade():
    with op.batch_alter_table("application_status_history") as batch:
        batch.drop_constraint("ck_apphist_from_status", type_="check")
        batch.drop_constraint("ck_apphist_to_status", type_="check")
        batch.drop_column("note")
    with op.batch_alter_table("application_trackers") as batch:
        batch.drop_constraint("ck_tracker_status", type_="check")
