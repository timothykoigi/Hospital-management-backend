"""Registration, login, logout, current user, password change."""
import secrets

from flask import Blueprint, g
from werkzeug.security import check_password_hash

from app.models.constants import GENDERS
from app.models.serializers import profile_for_user, public_user
from app.services.auth_service import create_session, revoke_session, revoke_user_sessions
from app.services.json_storage import get_store
from app.services.user_service import (
    create_patient_account,
    find_user_by_email,
    hash_password,
)
from app.utils.decorators import auth_required, current_user
from app.utils.errors import Forbidden, Unauthorized, ValidationError
from app.utils.rate_limit import rate_limit
from app.utils.responses import success
from app.utils.validators import Validator, get_json_body

bp = Blueprint("auth", __name__, url_prefix="/api/auth")

_dummy_hash = None


def _get_dummy_hash():
    """Used so unknown emails take about as long as wrong passwords (prevents user enumeration)."""
    global _dummy_hash
    if _dummy_hash is None:
        _dummy_hash = hash_password(secrets.token_hex(16))
    return _dummy_hash


def _session_payload(store, user):
    token, expires_at = create_session(store, user)
    return {
        "token": token,
        "token_type": "Bearer",
        "expires_at": expires_at,
        "user": public_user(user),
        "profile": profile_for_user(store, user),
    }


@bp.post("/register")
@rate_limit("register")
def register():
    """Public self-registration. Always creates a PATIENT account (role cannot be chosen)."""
    store = get_store()
    v = Validator(get_json_body())
    v.text("full_name", min_length=2, max_length=100)
    v.email("email")
    v.password("password")
    v.birth_date("date_of_birth")
    v.phone("phone", required=False)
    v.text("gender", required=False, choices=GENDERS, lower=True)
    clean = v.validate()
    user, _ = create_patient_account(store, **clean)
    return success(_session_payload(store, user), "Registration successful.", 201)


@bp.post("/login")
@rate_limit("login")
def login():
    store = get_store()
    data = get_json_body()
    email = data.get("email")
    password = data.get("password")
    errors = {}
    if not isinstance(email, str) or not email.strip():
        errors["email"] = "Email is required."
    if not isinstance(password, str) or not password:
        errors["password"] = "Password is required."
    if errors:
        raise ValidationError(errors)

    user = find_user_by_email(store, email)
    password_ok = check_password_hash(user["password_hash"] if user else _get_dummy_hash(), password)
    if not user or not password_ok:
        raise Unauthorized("Invalid email or password.", code="invalid_credentials")
    if not user["is_active"]:
        raise Forbidden("This account has been deactivated. Please contact the hospital.", code="account_disabled")
    return success(_session_payload(store, user), "Login successful.")


@bp.post("/logout")
@auth_required
def logout():
    revoke_session(get_store(), g.session_id)
    return success(None, "You have been logged out.")


@bp.get("/me")
@auth_required
def me():
    store = get_store()
    user = current_user()
    return success({"user": public_user(user), "profile": profile_for_user(store, user)})


@bp.post("/change-password")
@auth_required
def change_password():
    store = get_store()
    user = current_user()
    data = get_json_body()
    v = Validator(data)
    v.password("new_password")
    clean = v.validate()
    current = data.get("current_password")
    if not isinstance(current, str) or not check_password_hash(user["password_hash"], current):
        raise ValidationError({"current_password": "Your current password is incorrect."})
    store.update("users", user["id"], {"password_hash": hash_password(clean["new_password"])})
    revoke_user_sessions(store, user["id"], except_session_id=g.session_id)  # log out other devices
    return success(None, "Password changed successfully.")
