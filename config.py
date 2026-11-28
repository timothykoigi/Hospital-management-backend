"""Application configuration.

Values come from environment variables (optionally loaded from backend/.env).
Nothing secret is hard-coded here.
"""
import os
import secrets
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


def _csv(value):
    return [item.strip() for item in value.split(",") if item.strip()]


def _int(name, default):
    try:
        return int(os.environ.get(name) or default)
    except ValueError:
        return default


class Config:
    APP_ENV = os.environ.get("APP_ENV", "development").lower()

    # If SECRET_KEY is missing in development we create a temporary one.
    # (Everyone is logged out whenever the server restarts.)
    SECRET_KEY_IS_EXPLICIT = bool(os.environ.get("SECRET_KEY"))
    SECRET_KEY = os.environ.get("SECRET_KEY") or secrets.token_hex(32)

    DATA_DIR = Path(os.environ.get("DATA_DIR") or BASE_DIR / "data")
    CORS_ORIGINS = _csv(
        os.environ.get("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173")
    )

    SESSION_LIFETIME_HOURS = _int("SESSION_LIFETIME_HOURS", 8)
    MAX_CONTENT_LENGTH = 1024 * 1024  # 1 MB request bodies at most

    RATELIMIT_ENABLED = os.environ.get("RATELIMIT_ENABLED", "true").lower() != "false"
    # scope: (max requests, window in seconds) per client IP address
    RATE_LIMITS = {"login": (10, 300), "register": (5, 3600)}

    PASSWORD_HASH_METHOD = os.environ.get("PASSWORD_HASH_METHOD", "scrypt")

    APPOINTMENT_DURATION_MINUTES = 30
    CANCELLATION_MIN_HOURS = 2  # patients cannot cancel inside this window
    MAX_BOOKING_DAYS_AHEAD = 90


class TestingConfig(Config):
    TESTING = True
    SECRET_KEY = "test-only-secret-key"
    SECRET_KEY_IS_EXPLICIT = True
    RATELIMIT_ENABLED = False
    PASSWORD_HASH_METHOD = "pbkdf2:sha256:1000"  # fast hashing for tests only
