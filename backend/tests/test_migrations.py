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

    assert flask(url, "db", "downgrade").returncode == 0
    c = sqlite3.connect(path)
    assert "ck_opp_published_requires_verified" not in c.execute("select sql from sqlite_master where name='opportunities'").fetchone()[0]
    c.close()
    assert flask(url, "db", "upgrade").returncode == 0
