"""grant category.manage to existing university_admin roles

Revision ID: a3b6c8d0e2f4
Revises: f2a5b7c9d1e4
Create Date: 2026-12-27

``seed_roles_and_permissions`` only creates roles that are missing, so a default grant added later never reaches a
database that already has the role. This one-off data migration adds the grant (idempotently) for existing installs;
fresh installs get it from the seed. Reversible: the downgrade removes only this mapping.
"""
from alembic import op

revision = "a3b6c8d0e2f4"
down_revision = "f2a5b7c9d1e4"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    bind.exec_driver_sql(
        "INSERT INTO permissions (code, description) "
        "SELECT 'category.manage', 'Manage opportunity categories' "
        "WHERE NOT EXISTS (SELECT 1 FROM permissions WHERE code = 'category.manage') "
        "AND EXISTS (SELECT 1 FROM roles)")
    bind.exec_driver_sql(
        "INSERT INTO role_permissions (role_id, permission_id) "
        "SELECT r.id, p.id FROM roles r JOIN permissions p ON p.code = 'category.manage' "
        "WHERE r.name = 'university_admin' AND NOT EXISTS "
        "(SELECT 1 FROM role_permissions rp WHERE rp.role_id = r.id AND rp.permission_id = p.id)")


def downgrade():
    op.get_bind().exec_driver_sql(
        "DELETE FROM role_permissions WHERE role_id IN (SELECT id FROM roles WHERE name = 'university_admin') "
        "AND permission_id IN (SELECT id FROM permissions WHERE code = 'category.manage')")
