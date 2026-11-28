"""Authentication and role decorators for routes.

    @bp.get("/something")
    @roles_required("admin", "doctor")
    def something(): ...
"""
from functools import wraps

from flask import g, request

from app.services.auth_service import authenticate_token
from app.services.json_storage import get_store
from app.utils.errors import Forbidden, Unauthorized


def _authenticate():
    parts = request.headers.get("Authorization", "").split()
    if len(parts) != 2 or parts[0].lower() != "bearer":
        raise Unauthorized("Authentication required. Send 'Authorization: Bearer <token>'.")
    g.current_user, g.session_id = authenticate_token(get_store(), parts[1])


def auth_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        _authenticate()
        return fn(*args, **kwargs)

    return wrapper


def roles_required(*roles):
    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            _authenticate()
            if g.current_user["role"] not in roles:
                raise Forbidden("You do not have permission to perform this action.")
            return fn(*args, **kwargs)

        return wrapper

    return decorator


def current_user():
    return g.current_user


def _own_profile(collection):
    user = g.current_user
    profile = next((r for r in get_store().read(collection) if r["user_id"] == user["id"]), None)
    if profile is None:
        raise Forbidden("No profile is linked to this account.")
    return profile


def current_doctor():
    return _own_profile("doctors")


def current_patient():
    return _own_profile("patients")
