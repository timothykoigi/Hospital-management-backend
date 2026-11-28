"""Small shared helpers."""
import uuid
from datetime import date, datetime, timezone


def new_id(prefix):
    """Unique, non-guessable identifier such as 'doc_3f9a1c0b7d2e'."""
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


def now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def today_str():
    return date.today().isoformat()
