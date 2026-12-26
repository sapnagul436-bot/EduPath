"""ai_messages.sources: the opportunities an assistant answer was grounded in

Revision ID: f2a5b7c9d1e4
Revises: e1f4a6b8c2d3
"""
import sqlalchemy as sa
from alembic import op

revision = "f2a5b7c9d1e4"
down_revision = "e1f4a6b8c2d3"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("ai_messages") as batch:
        batch.add_column(sa.Column("sources", sa.JSON(), nullable=True))


def downgrade():
    with op.batch_alter_table("ai_messages") as batch:
        batch.drop_column("sources")
