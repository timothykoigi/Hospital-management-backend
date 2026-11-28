"""Session handling.

Authentication method: opaque bearer tokens with server-side sessions.

* On login we create a random 256-bit token and return it ONCE to the client.
* We only store an HMAC of the token (keyed with SECRET_KEY) in sessions.json, so a leaked
  data file does not reveal usable tokens.
* Every request looks the session up, so logout, password changes and deactivating an
  account take effect immediately (unlike stateless JWTs, which stay valid until expiry).
"""
import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone

from flask import current_app

from app.utils.errors import Unauthorized


def _digest(token):
    key = current_app.config["SECRET_KEY"].encode()
    return hmac.new(key, token.encode(), hashlib.sha256).hexdigest()


def _expired(session):
    return datetime.fromisoformat(session["expires_at"]) <= datetime.now(timezone.utc)


def create_session(store, user):
    token = secrets.token_urlsafe(32)
    now = datetime.now(timezone.utc)
    expires = now + timedelta(hours=current_app.config["SESSION_LIFETIME_HOURS"])
    record = {
        "id": _digest(token),
        "user_id": user["id"],
        "created_at": now.isoformat(timespec="seconds"),
        "expires_at": expires.isoformat(timespec="seconds"),
    }
    with store.transaction("sessions") as sessions:
        sessions[:] = [s for s in sessions if not _expired(s)]  # tidy old sessions
        sessions.append(record)
    return token, record["expires_at"]


def authenticate_token(store, token):
    session_id = _digest(token)
    session = store.get("sessions", session_id)
    if not session or _expired(session):
        raise Unauthorized("Your session is invalid or has expired. Please log in again.")
    user = store.get("users", session["user_id"])
    if not user or not user["is_active"]:
        raise Unauthorized("Your session is invalid or has expired. Please log in again.")
    return user, session_id


def revoke_session(store, session_id):
    store.delete("sessions", session_id)


def revoke_user_sessions(store, user_id, except_session_id=None):
    with store.transaction("sessions") as sessions:
        sessions[:] = [
            s for s in sessions if s["user_id"] != user_id or s["id"] == except_session_id
        ]
