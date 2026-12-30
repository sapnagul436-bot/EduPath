"""opportunities: published rows must be verified (check constraint)

Revision ID: b7c1d2e3f4a5
Revises: ed6902fabd21
"""
from alembic import op

revision = "b7c1d2e3f4a5"
down_revision = "ed6902fabd21"
branch_labels = None
depends_on = None

NAME = "ck_opp_published_requires_verified"
EXPR = "publication_status <> 'published' OR verification_status = 'verified'"


def upgrade():
    with op.batch_alter_table("opportunities") as batch:
        batch.create_check_constraint(NAME, EXPR)


def downgrade():
    with op.batch_alter_table("opportunities") as batch:
        batch.drop_constraint(NAME, type_="check")
