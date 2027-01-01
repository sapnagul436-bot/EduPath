"""Environment-driven configuration. No secrets live in this file."""
import os
from datetime import timedelta
from urllib.parse import quote_plus


def _bool(name: str, default: bool = False) -> bool:
    return os.environ.get(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


def _mysql_uri() -> str:
    user = os.environ.get("MYSQL_USER", "edupath")
    password = quote_plus(os.environ.get("MYSQL_PASSWORD", ""))
    host = os.environ.get("MYSQL_HOST", "127.0.0.1")
    port = os.environ.get("MYSQL_PORT", "3306")
    name = os.environ.get("MYSQL_DATABASE", "edupath")
    return f"mysql+pymysql://{user}:{password}@{host}:{port}/{name}?charset=utf8mb4"


class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY", "")
    SQLALCHEMY_DATABASE_URI = os.environ.get("DATABASE_URL") or _mysql_uri()
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {"pool_pre_ping": True, "pool_recycle": 280}

    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = _bool("SESSION_COOKIE_SECURE", False)
    PERMANENT_SESSION_LIFETIME = timedelta(hours=int(os.environ.get("SESSION_HOURS", "12")))
    WTF_CSRF_ENABLED = True
    WTF_CSRF_TIME_LIMIT = None

    RATELIMIT_ENABLED = True
    RATELIMIT_STORAGE_URI = os.environ.get("RATELIMIT_STORAGE_URI", "memory://")
    RATELIMIT_LOGIN = os.environ.get("RATELIMIT_LOGIN", "10 per minute")
    RATELIMIT_REGISTER = os.environ.get("RATELIMIT_REGISTER", "10 per hour")
    RATELIMIT_PASSWORD_RESET = os.environ.get("RATELIMIT_PASSWORD_RESET", "5 per hour")
    RATELIMIT_RECOMMEND = os.environ.get("RATELIMIT_RECOMMEND", "60 per minute")
    RATELIMIT_ASSISTANT = os.environ.get("RATELIMIT_ASSISTANT", "20 per minute")
    RATELIMIT_EXPORT = os.environ.get("RATELIMIT_EXPORT", "30 per hour")  # report downloads
    RATELIMIT_TRACKING = os.environ.get("RATELIMIT_TRACKING", "120 per minute")  # save/unsave/application writes
    # "closing soon and a good match" alerts: only Eligible opportunities scoring at least this (0-100)
    REMINDER_MIN_RELEVANCE = float(os.environ.get("REMINDER_MIN_RELEVANCE", "60"))
    # Score only on the profile data a student has supplied, discounted for what is missing (see ai_engine ScoringConfig)
    RECOMMENDATION_ADAPT_TO_PROFILE = os.environ.get("RECOMMENDATION_ADAPT_TO_PROFILE", "true").lower() not in ("0", "false", "no")

    CORS_ORIGINS = [o.strip() for o in os.environ.get("CORS_ORIGINS", "").split(",") if o.strip()]
    PASSWORD_RESET_MAX_AGE_SECONDS = int(os.environ.get("PASSWORD_RESET_MAX_AGE_SECONDS", "3600"))
    PASSWORD_MIN_LENGTH = 8
    PASSWORD_HASH_METHOD = "pbkdf2:sha256:600000"

    # When true, the person who verifies an opportunity must not be its creator
    # (super administrators are exempt). Off by default so a one-admin university can operate.
    OPPORTUNITY_SEPARATE_VERIFIER = _bool("OPPORTUNITY_SEPARATE_VERIFIER", False)

    MAIL_ENABLED = _bool("MAIL_ENABLED", False)
    MAIL_SERVER = os.environ.get("MAIL_SERVER", "")
    MAIL_PORT = int(os.environ.get("MAIL_PORT", "587"))
    MAIL_USERNAME = os.environ.get("MAIL_USERNAME", "")
    MAIL_PASSWORD = os.environ.get("MAIL_PASSWORD", "")
    MAIL_USE_TLS = _bool("MAIL_USE_TLS", True)
    MAIL_FROM = os.environ.get("MAIL_FROM", "no-reply@edupath.local")
    APP_BASE_URL = os.environ.get("APP_BASE_URL", "http://localhost:5000")
    # Deadlines are calendar dates: "today" is evaluated in this IANA timezone (UET Mardan is Asia/Karachi, UTC+5)
    APP_TIMEZONE = os.environ.get("APP_TIMEZONE", "Asia/Karachi")
    TRUSTED_PROXY_HOPS = int(os.environ.get("TRUSTED_PROXY_HOPS", "0"))  # 0 = never trust X-Forwarded-* headers

    LLM_PROVIDER = os.environ.get("LLM_PROVIDER", "")
    LLM_API_KEY = os.environ.get("LLM_API_KEY", "")
    LLM_MODEL = os.environ.get("LLM_MODEL", "")


def _test_database_url() -> str:
    """TEST_DATABASE_URL, or in-memory SQLite. Under pytest-xdist each worker gets its own database (``<name>_gw0`` ...)."""
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        return "sqlite://"
    worker = os.environ.get("PYTEST_XDIST_WORKER")
    if worker:
        import re
        url = re.sub(r"(/[^/?]+)(\?|$)", lambda m: f"{m.group(1)}_{worker}{m.group(2)}", url, count=1)
    return url


class DevelopmentConfig(Config):
    DEBUG = True
    SECRET_KEY = os.environ.get("SECRET_KEY") or "dev-only-insecure-key"


class TestingConfig(Config):
    TESTING = True
    SECRET_KEY = "testing-secret-key"
    PASSWORD_HASH_METHOD = "pbkdf2:sha256:1000"  # test speed only; production keeps 600k iterations
    # In-memory SQLite by default. TEST_DATABASE_URL (e.g. mysql+pymysql://...) runs the same suite on a real server;
    # the database it names is dropped and recreated by the fixtures, so point it at a scratch database only.
    SQLALCHEMY_DATABASE_URI = _test_database_url()
    # On a real server a leaked transaction would make the next DROP TABLE wait for a metadata lock forever; fail fast
    # with a clear lock-timeout error naming the problem instead (diagnostic guard only; it cannot hide a failure).
    SQLALCHEMY_ENGINE_OPTIONS = ({"connect_args": {"init_command": "SET SESSION lock_wait_timeout=60"}}
                                 if os.environ.get("TEST_DATABASE_URL", "").startswith("mysql")
                                 else {} if os.environ.get("TEST_DATABASE_URL")
                                 else {"connect_args": {"check_same_thread": False}})
    WTF_CSRF_ENABLED = False
    RATELIMIT_ENABLED = False
    MAIL_ENABLED = False


class ProductionConfig(Config):
    DEBUG = False
    SESSION_COOKIE_SECURE = _bool("SESSION_COOKIE_SECURE", True)  # secure by default; set false only for a plain-HTTP local demo

    @classmethod
    def validate(cls) -> None:
        if not cls.SECRET_KEY or len(cls.SECRET_KEY) < 32:
            raise RuntimeError("SECRET_KEY must be set to a random value of at least 32 characters in production.")


CONFIGS = {
    "development": DevelopmentConfig,
    "testing": TestingConfig,
    "production": ProductionConfig,
}
