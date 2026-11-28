"""Creating and managing accounts (users + their doctor/patient profiles)."""
from flask import current_app
from werkzeug.security import generate_password_hash

from app.services.auth_service import revoke_user_sessions
from app.utils.errors import Conflict
from app.utils.helpers import new_id, now_iso


def hash_password(password, method=None):
    method = method or current_app.config.get("PASSWORD_HASH_METHOD", "scrypt")
    return generate_password_hash(password, method=method)


def find_user_by_email(store, email):
    email = email.strip().lower()
    return next((u for u in store.read("users") if u["email"] == email), None)


def create_user(store, *, email, password, role, full_name, is_active=True):
    """Insert a user. The email-uniqueness check and insert happen under one lock."""
    password_hash = hash_password(password)
    stamp = now_iso()
    user = {
        "id": new_id("usr"),
        "email": email.strip().lower(),
        "password_hash": password_hash,
        "role": role,
        "full_name": full_name,
        "is_active": is_active,
        "created_at": stamp,
        "updated_at": stamp,
    }
    with store.transaction("users") as users:
        if any(u["email"] == user["email"] for u in users):
            raise Conflict(
                "An account with this email already exists.",
                code="email_taken",
                details={"email": "This email is already registered."},
            )
        users.append(user)
    return user


def create_patient_account(store, *, password, is_active=True, **fields):
    user = create_user(
        store,
        email=fields["email"],
        password=password,
        role="patient",
        full_name=fields["full_name"],
        is_active=is_active,
    )
    stamp = now_iso()
    patient = {
        "id": new_id("pat"),
        "user_id": user["id"],
        "full_name": fields["full_name"],
        "email": user["email"],
        "phone": fields.get("phone", ""),
        "date_of_birth": fields["date_of_birth"],
        "gender": fields.get("gender", ""),
        "address": fields.get("address", ""),
        "blood_group": fields.get("blood_group", ""),
        "emergency_contact_name": fields.get("emergency_contact_name", ""),
        "emergency_contact_phone": fields.get("emergency_contact_phone", ""),
        "is_active": is_active,
        "created_at": stamp,
        "updated_at": stamp,
    }
    try:
        store.insert("patients", patient)
    except Exception:
        store.delete("users", user["id"])  # JSON files have no multi-file transactions
        raise
    return user, patient


def create_doctor_account(store, *, password, is_active=True, **fields):
    user = create_user(
        store,
        email=fields["email"],
        password=password,
        role="doctor",
        full_name=fields["full_name"],
        is_active=is_active,
    )
    stamp = now_iso()
    doctor = {
        "id": new_id("doc"),
        "user_id": user["id"],
        "full_name": fields["full_name"],
        "email": user["email"],
        "phone": fields.get("phone", ""),
        "department_id": fields["department_id"],
        "speciality": fields["speciality"],
        "bio": fields.get("bio", ""),
        "years_experience": fields.get("years_experience", 0),
        "consultation_fee": fields.get("consultation_fee"),
        "available_days": fields.get("available_days", [0, 1, 2, 3, 4]),
        "work_start": fields.get("work_start", "09:00"),
        "work_end": fields.get("work_end", "17:00"),
        "is_active": is_active,
        "created_at": stamp,
        "updated_at": stamp,
    }
    try:
        store.insert("doctors", doctor)
    except Exception:
        store.delete("users", user["id"])
        raise
    return user, doctor


def set_account_active(store, user_id, active):
    """Activate/deactivate a user and the profile linked to it. Deactivation logs them out."""
    store.update("users", user_id, {"is_active": active})
    for collection in ("doctors", "patients"):
        with store.transaction(collection) as records:
            for record in records:
                if record["user_id"] == user_id:
                    record["is_active"] = active
                    record["updated_at"] = now_iso()
    if not active:
        revoke_user_sessions(store, user_id)
