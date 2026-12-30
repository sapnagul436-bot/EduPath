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

    R_TRACKING, R_INTERESTS, R_PUBLISHED, R_INITIAL = "d9e3f5a7b1c2", "c8d2e4f6a7b9", "b7c1d2e3f4a5", "ed6902fabd21"

    def table_sql(name):
        conn = sqlite3.connect(path)
        try:
            return conn.execute("select sql from sqlite_master where name=?", (name,)).fetchone()[0]
        finally:
            conn.close()

    def hist_columns():
        conn = sqlite3.connect(path)
        try:
            return {r[1] for r in conn.execute("pragma table_info(application_status_history)")}
        finally:
            conn.close()

    # application tracking rows written at head must survive the whole down/up cycle (and bad statuses are refused)
    c = sqlite3.connect(path)
    c.execute("insert into application_trackers (user_id, opportunity_id, status, created_at, updated_at) "
              "values (1, 1, 'applied', '2030-01-01', '2030-01-01')")
    c.execute("insert into application_status_history (tracker_id, from_status, to_status, note, created_at) "
              "values (1, 'interested', 'applied', 'sent CV', '2030-01-01')")
    with pytest.raises(sqlite3.IntegrityError):
        c.execute("insert into application_trackers (user_id, opportunity_id, status, created_at, updated_at) "
                  "values (2, 1, 'submitted_to_org', '2030-01-01', '2030-01-01')")
    with pytest.raises(sqlite3.IntegrityError):
        c.execute("insert into application_status_history (tracker_id, to_status, created_at) "
                  "values (1, 'bogus', '2030-01-01')")
    c.commit()
    c.close()
    assert "ck_tracker_status" in table_sql("application_trackers") and "note" in hist_columns()

    # a notification written at head (new columns populated) must survive the cycle too
    c = sqlite3.connect(path)
    c.execute("insert into notifications (user_id, type, category, title, message_key, params, dedupe_key, is_read, "
              "created_at) values (1, 'deadline_reminder', 'deadline_reminders', 'T', 'deadline_saved', "
              "'{\"days_left\": 3}', 'k1', 0, '2030-01-01')")
    c.commit()
    c.close()

    def notif_columns():
        conn = sqlite3.connect(path)
        try:
            return {r[1] for r in conn.execute("pragma table_info(notifications)")}
        finally:
            conn.close()

    def tables():
        conn = sqlite3.connect(path)
        try:
            return {r[0] for r in conn.execute("select name from sqlite_master where type='table'")}
        finally:
            conn.close()

    assert "notification_preferences" in tables() and {"category", "message_key", "params", "read_at",
                                                       "emailed_at"} <= notif_columns()
    # step down 0: notification centre removed, rows kept with their original columns
    assert flask(url, "db", "downgrade", R_TRACKING).returncode == 0
    assert "notification_preferences" not in tables() and "category" not in notif_columns()
    c = sqlite3.connect(path)
    assert c.execute("select type, title from notifications").fetchall() == [("deadline_reminder", "T")]
    c.close()
    assert flask(url, "db", "upgrade").returncode == 0  # and straight back up: tracker data still intact below
    assert "notification_preferences" in tables()

    # step down 1: application checks + note removed, related_interests and the publish constraint still present
    assert flask(url, "db", "downgrade", R_INTERESTS).returncode == 0
    assert "ck_tracker_status" not in table_sql("application_trackers") and "note" not in hist_columns()
    assert "related_interests" in columns()

    # step down 2: related_interests removed, publish constraint kept
    assert flask(url, "db", "downgrade", R_PUBLISHED).returncode == 0
    assert "related_interests" not in columns()
    assert "ck_opp_published_requires_verified" in ddl_now()

    # step down 3: publish constraint removed
    assert flask(url, "db", "downgrade", R_INITIAL).returncode == 0
    assert "ck_opp_published_requires_verified" not in ddl_now()

    # and all the way back up to head: everything restored, and data written before the cycle survived
    assert flask(url, "db", "upgrade").returncode == 0
    assert "related_interests" in columns() and "note" in hist_columns()
    assert "ck_opp_published_requires_verified" in ddl_now() and "ck_tracker_status" in table_sql("application_trackers")
    c = sqlite3.connect(path)
    assert c.execute("select count(*) from opportunities").fetchone()[0] == 1
    assert c.execute("select status from application_trackers").fetchall() == [("applied",)]
    assert c.execute("select to_status from application_status_history").fetchall() == [("applied",)]
    assert c.execute("select count(*) from notifications").fetchone()[0] == 1
    assert c.execute("select category from notifications").fetchone()[0] == "general", "re-added column takes its default"
    c.close()


def test_single_alembic_head():
    """Two heads would break `flask db upgrade`; guard against merge-induced branching."""
    r = flask("sqlite://", "db", "heads")
    assert r.returncode == 0, r.stderr[-800:]
    heads = [ln for ln in (r.stdout + r.stderr).splitlines() if "(head)" in ln]
    assert len(heads) == 1, heads
    assert "b7c9d1e3f5a6" in heads[0]


def test_every_timestamp_column_keeps_microseconds_on_mysql():
    """DATETIME without a fraction ties rows written within one second (MySQL). Guard every column, now and later."""
    from sqlalchemy import DateTime
    from sqlalchemy.dialects import mysql
    from app.extensions import db
    bad = []
    for table in db.metadata.sorted_tables:
        for col in table.columns:
            if isinstance(col.type, DateTime) and not str(col.type.compile(dialect=mysql.dialect())).startswith("DATETIME(6)"):
                bad.append(f"{table.name}.{col.name}")
    assert not bad, f"use DateTime6 (models/base.py) for: {bad}"
