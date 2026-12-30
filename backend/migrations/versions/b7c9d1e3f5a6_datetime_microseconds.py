"""keep microseconds in every timestamp column on MySQL

MySQL's plain DATETIME has whole-second precision. Rows written within one second then share a timestamp, so
"most recently updated" lists and history ordering depend on luck. Convert every whole-second DATETIME column to
DATETIME(6), keeping nullability. Values are preserved (they just gain .000000). No-op on SQLite, which already
stores the fraction. Idempotent: columns that are already DATETIME(6) are not touched.

Revision ID: b7c9d1e3f5a6
Revises: a3b6c8d0e2f4
"""
from alembic import op

revision = "b7c9d1e3f5a6"
down_revision = "a3b6c8d0e2f4"
branch_labels = None
depends_on = None

_FIND = """
SELECT TABLE_NAME, COLUMN_NAME, IS_NULLABLE, COLUMN_DEFAULT, EXTRA
FROM information_schema.COLUMNS
WHERE TABLE_SCHEMA = DATABASE() AND DATA_TYPE = 'datetime' AND TABLE_NAME <> 'alembic_version'
  AND {cond}
ORDER BY TABLE_NAME, ORDINAL_POSITION
"""


def _retype(precision_condition, new_type):
    conn = op.get_bind()
    if conn.dialect.name != "mysql":
        return
    rows = conn.exec_driver_sql(_FIND.format(cond=precision_condition)).fetchall()
    for table, column, nullable, default, extra in rows:
        if default is not None or extra:  # server-side defaults / ON UPDATE: none exist today; never alter silently
            continue
        null = "NULL" if nullable == "YES" else "NOT NULL"
        conn.exec_driver_sql(f"ALTER TABLE `{table}` MODIFY COLUMN `{column}` {new_type} {null}")


def upgrade():
    _retype("(DATETIME_PRECISION IS NULL OR DATETIME_PRECISION = 0)", "DATETIME(6)")


def downgrade():
    _retype("DATETIME_PRECISION = 6", "DATETIME")
