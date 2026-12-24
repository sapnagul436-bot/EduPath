"""opportunities: add related_interests (interest tags for student-interest matching)

Revision ID: c8d2e4f6a7b9
Revises: b7c1d2e3f4a5
"""
import sqlalchemy as sa
from alembic import op

revision = "c8d2e4f6a7b9"
down_revision = "b7c1d2e3f4a5"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("opportunities") as batch:
        batch.add_column(sa.Column("related_interests", sa.Text(), nullable=True))


def downgrade():
    with op.batch_alter_table("opportunities") as batch:
        batch.drop_column("related_interests")
