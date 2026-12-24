"""Run the real Alembic migrations on a scratch SQLite file (MySQL is exercised separately, see docs)."""
import os
import sqlite3
import subprocess
import sys

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))


def flask(db_url, *args):
    env = {**os.environ, "DATABASE_URL": db_url, "FLASK_ENV": "development", "SECRET_KEY": "x"}
    return subprocess.run([sys.executable, "-m", "flask", "--app", "backend/run.py", *args], cwd=ROOT, env=env,
                          capture_output=True, text=True, timeout=120)


def test_upgrade_downgrade_upgrade_and_published_requires_verified(tmp_path):
    path = tmp_path / "mig.db"
    url = f"sqlite:///{path}"
    r = flask(url, "db", "upgrade")
    assert r.returncode == 0, r.stderr[-1500:]

    c = sqlite3.connect(path)
    ddl = c.execute("select sql from sqlite_master where name='opportunities'").fetchone()[0]
    assert "ck_opp_published_requires_verified" in ddl
    c.execute("insert into opportunity_categories (slug, name, is_active) values ('x', 'X', 1)")
    cols = ("title, category_id, location_type, status, verification_status, publication_status, created_at, updated_at")
    row = "'T', 1, 'online', 'draft', '{v}', '{p}', '2030-01-01', '2030-01-01'"
    with pytest.raises(sqlite3.IntegrityError):
        c.execute(f"insert into opportunities ({cols}) values ({row.format(v='unverified', p='published')})")
    c.execute(f"insert into opportunities ({cols}) values ({row.format(v='verified', p='published')})")
    c.commit()
    c.close()

    def columns():
        conn = sqlite3.connect(path)
        try:
            return {r[1] for r in conn.execute("pragma table_info(opportunities)")}
        finally:
            conn.close()

    def ddl_now():
        conn = sqlite3.connect(path)
        try:
            return conn.execute("select sql from sqlite_master where name='opportunities'").fetchone()[0]
        finally:
            conn.close()

    # head = c8d2e4f6a7b9 (related_interests); one step down keeps the CHECK constraint
    assert "related_interests" in columns()
    assert flask(url, "db", "downgrade").returncode == 0
    assert "related_interests" not in columns()
    assert "ck_opp_published_requires_verified" in ddl_now()

    # second step down removes the constraint (b7c1d2e3f4a5)
    assert flask(url, "db", "downgrade").returncode == 0
    assert "ck_opp_published_requires_verified" not in ddl_now()

    # and back up to head: both restored, and the row inserted earlier survived the whole cycle
    assert flask(url, "db", "upgrade").returncode == 0
    assert "related_interests" in columns()
    assert "ck_opp_published_requires_verified" in ddl_now()
    c = sqlite3.connect(path)
    assert c.execute("select count(*) from opportunities").fetchone()[0] == 1
    c.close()


def test_single_alembic_head():
    """Two heads would break `flask db upgrade`; guard against merge-induced branching."""
    r = flask("sqlite://", "db", "heads")
    assert r.returncode == 0, r.stderr[-800:]
    heads = [ln for ln in (r.stdout + r.stderr).splitlines() if "(head)" in ln]
    assert len(heads) == 1, heads
    assert "c8d2e4f6a7b9" in heads[0]
