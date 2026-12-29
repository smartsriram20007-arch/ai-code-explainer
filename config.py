import os
import secrets
from pathlib import Path
from urllib.parse import quote_plus

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


def _build_database_uri() -> str:
    """Resolve DATABASE_URL, falling back to MySQL env vars or local SQLite."""
    explicit_url = os.getenv("DATABASE_URL", "").strip()
    if explicit_url:
        return explicit_url

    use_mysql = os.getenv("USE_MYSQL", "false").strip().lower() in ("1", "true", "yes")
    if use_mysql:
        user = quote_plus(os.getenv("MYSQL_USER", "root"))
        password = quote_plus(os.getenv("MYSQL_PASSWORD", ""))
        host = os.getenv("MYSQL_HOST", "localhost")
        port = os.getenv("MYSQL_PORT", "3306")
        db_name = os.getenv("MYSQL_DATABASE", "ai_code_explainer")
        return f"mysql+pymysql://{user}:{password}@{host}:{port}/{db_name}?charset=utf8mb4"

    db_dir = BASE_DIR / "database"
    db_dir.mkdir(parents=True, exist_ok=True)
    return f"sqlite:///{db_dir / 'ai_code_explainer.db'}"


class Config:
    """Central Flask application configuration driven by environment variables."""

    SECRET_KEY = os.getenv("SECRET_KEY") or secrets.token_hex(32)
    SQLALCHEMY_DATABASE_URI = _build_database_uri()
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {"pool_pre_ping": True}

    # Session & Cookie Security
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = os.getenv("SESSION_COOKIE_SECURE", "false").strip().lower() in (
        "1",
        "true",
        "yes",
    )

    # CSRF Protection
    WTF_CSRF_ENABLED = True
    WTF_CSRF_TIME_LIMIT = 3600

    # Input & Upload Limits (matches SRS: 50,000 characters max code size)
    MAX_CODE_LENGTH = 50_000
    MAX_CONTENT_LENGTH = 512 * 1024  # 512 KB max request payload
    ALLOWED_UPLOAD_EXTENSIONS = {
        ".py": "Python",
        ".c": "C",
        ".h": "C",
        ".cpp": "C++",
        ".cc": "C++",
        ".cxx": "C++",
        ".hpp": "C++",
        ".java": "Java",
        ".js": "JavaScript",
        ".mjs": "JavaScript",
        ".html": "HTML",
        ".htm": "HTML",
    }
    SUPPORTED_LANGUAGES = ["Python", "C", "C++", "Java", "JavaScript", "HTML"]

    # AI Provider Settings (server-side only, never sent to client)
    AI_API_KEY = (os.getenv("AI_API_KEY") or os.getenv("OPENAI_API_KEY") or "").strip()
    AI_BASE_URL = os.getenv("AI_BASE_URL", "https://api.openai.com/v1").strip()
    AI_MODEL = os.getenv("AI_MODEL", "gpt-4o-mini").strip()
    AI_TIMEOUT_SECONDS = int(os.getenv("AI_TIMEOUT_SECONDS", "60"))

    # Rate Limiting
    RATELIMIT_DEFAULT = os.getenv("RATELIMIT_DEFAULT", "120 per hour")
    RATELIMIT_AI = os.getenv("RATELIMIT_AI", "20 per minute")
    RATELIMIT_STORAGE_URI = os.getenv("RATELIMIT_STORAGE_URI", "memory://")


class TestingConfig(Config):
    TESTING = True
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    WTF_CSRF_ENABLED = False
    RATELIMIT_ENABLED = False
