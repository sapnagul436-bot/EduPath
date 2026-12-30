"""Rate-limit storage: the shared (Redis) store really is shared; memory:// is per process; production warns."""
import logging
import os

import pytest

from app import create_app
from app.config import ProductionConfig, TestingConfig
from app.extensions import db, limiter

_contexts = []


@pytest.fixture(autouse=True)
def _cleanup():
    yield
    while _contexts:
        db.session.remove()
        db.drop_all()
        _contexts.pop().pop()

REDIS = os.environ.get("TEST_REDIS_URL")


def _app_with(uri, monkeypatch, limit="3 per minute"):
    monkeypatch.setattr(TestingConfig, "RATELIMIT_ENABLED", True)
    monkeypatch.setattr(TestingConfig, "RATELIMIT_STORAGE_URI", uri)
    monkeypatch.setattr(TestingConfig, "RATELIMIT_LOGIN", limit)
    # These tests are about the limiter, not the database: pin throwaway in-memory SQLite even when the suite runs
    # on MySQL (several apps on one MySQL database would block each other's teardown on metadata locks).
    monkeypatch.setattr(TestingConfig, "SQLALCHEMY_DATABASE_URI", "sqlite://")
    monkeypatch.setattr(TestingConfig, "SQLALCHEMY_ENGINE_OPTIONS", {"connect_args": {"check_same_thread": False}})
    app = create_app("testing")
    ctx = app.app_context()
    ctx.push()
    db.create_all()
    _contexts.append(ctx)
    return app


def _codes(app, n):
    c = app.test_client()
    return [c.post("/api/v1/auth/login", json={"email": "nobody@example.com", "password": "x"}).status_code
            for _ in range(n)]


def test_memory_storage_is_per_process(monkeypatch):
    first = _codes(_app_with("memory://", monkeypatch), 4)
    assert first == [401, 401, 401, 429]
    # a second "worker" (fresh app, fresh storage) starts counting from zero again
    second = _codes(_app_with("memory://", monkeypatch), 3)
    assert second == [401, 401, 401]


@pytest.mark.skipif(not REDIS, reason="set TEST_REDIS_URL=redis://host:port/db to run against a real Redis")
def test_redis_storage_is_shared_between_workers(monkeypatch):
    import redis
    r = redis.Redis.from_url(REDIS)
    r.flushdb()
    try:
        first = _codes(_app_with(REDIS, monkeypatch), 3)
        assert first == [401, 401, 401]
        # a different app instance (another worker / a restart) still sees the three recorded attempts
        second = _codes(_app_with(REDIS, monkeypatch), 2)
        assert second == [429, 429]
        assert type(limiter._storage).__name__ == "RedisStorage"
    finally:
        r.flushdb()


def test_production_warns_when_limits_are_not_shared(monkeypatch, caplog):
    monkeypatch.setenv("FLASK_ENV", "production")
    monkeypatch.setattr(ProductionConfig, "SECRET_KEY", "x" * 40, raising=False)
    monkeypatch.setattr(ProductionConfig, "SQLALCHEMY_DATABASE_URI", "sqlite://", raising=False)
    monkeypatch.setattr(ProductionConfig, "RATELIMIT_STORAGE_URI", "memory://", raising=False)
    caplog.set_level(logging.WARNING)
    create_app("production")
    assert any("RATELIMIT_STORAGE_URI is memory://" in r.getMessage() for r in caplog.records)
    caplog.clear()
    monkeypatch.setattr(ProductionConfig, "RATELIMIT_STORAGE_URI", "redis://localhost:6399/0", raising=False)
    create_app("production")  # constructing the limiter does not connect; no warning when shared storage is set
    assert not any("RATELIMIT_STORAGE_URI is memory://" in r.getMessage() for r in caplog.records)
