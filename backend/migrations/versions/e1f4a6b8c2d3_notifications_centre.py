"""notifications: categories, bilingual message keys, read/email timestamps, per-user preferences

Additive and reversible. Existing notifications keep their title/body (they render as legacy rows) and get a
``category`` derived from their type. No data is removed.

Revision ID: e1f4a6b8c2d3
Revises: d9e3f5a7b1c2
"""
import sqlalchemy as sa
from alembic import op

revision = "e1f4a6b8c2d3"
down_revision = "d9e3f5a7b1c2"
branch_labels = None
depends_on = None

_REVIEW_TYPES = ("opportunity_approved", "opportunity_rejected", "opportunity_published", "opportunity_verified",
                 "organization_verified", "organization_rejected")


def upgrade():
    with op.batch_alter_table("notifications") as batch:
        batch.add_column(sa.Column("category", sa.String(30), nullable=False, server_default="general"))
        batch.add_column(sa.Column("message_key", sa.String(60), nullable=True))
        batch.add_column(sa.Column("params", sa.JSON(), nullable=True))
        batch.add_column(sa.Column("read_at", sa.DateTime(), nullable=True))
        batch.add_column(sa.Column("emailed_at", sa.DateTime(), nullable=True))
        batch.create_index("ix_notif_user_created", ["user_id", "created_at"])
    types = ", ".join(f"'{t}'" for t in _REVIEW_TYPES)
    op.execute(f"UPDATE notifications SET category = 'review_updates' WHERE type IN ({types})")
    # legacy rows were never emailed by this system; do not let the first email job mail old history
    op.execute("UPDATE notifications SET emailed_at = created_at")
    op.create_table(
        "notification_preferences",
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("application_updates", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("deadline_reminders", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("saved_opportunity_updates", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("review_updates", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("reminder_days", sa.String(40), nullable=False, server_default="7,3,1"),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )


def downgrade():
    op.drop_table("notification_preferences")
    with op.batch_alter_table("notifications") as batch:
        batch.drop_index("ix_notif_user_created")
        batch.drop_column("emailed_at")
        batch.drop_column("read_at")
        batch.drop_column("params")
        batch.drop_column("message_key")
        batch.drop_column("category")
