"""Patient management. Doctors only see patients they have appointments with."""
from flask import Blueprint, request

from app.models.constants import BLOOD_GROUPS, GENDERS
from app.models.serializers import patient_view
from app.services.access_control import authorized_patient_ids, doctor_can_view_patient
from app.services.activity_service import log_activity
from app.services.appointment_service import cancel_future_appointments
from app.services.json_storage import get_store
from app.services.user_service import create_patient_account, set_account_active
from app.utils.decorators import auth_required, current_doctor, current_patient, current_user, roles_required
from app.utils.errors import Forbidden, NotFound
from app.models.constants import PATIENT_VIEW_STATUSES
from app.utils.responses import paginate, success
from app.utils.validators import Validator, get_json_body

bp = Blueprint("patients", __name__, url_prefix="/api/patients")


def _profile_validator(data, partial, admin):
    v = Validator(data, partial=partial)
    v.phone("phone", required=False)
    v.text("address", required=False, max_length=300)
    v.text("blood_group", required=False, choices=BLOOD_GROUPS)
    v.text("emergency_contact_name", required=False, max_length=100)
    v.phone("emergency_contact_phone", required=False)
    v.text("full_name", min_length=2, max_length=100, required=not partial)
    if admin:
        v.birth_date("date_of_birth", required=not partial)
        v.text("gender", required=False, choices=GENDERS, lower=True)
    return v


@bp.get("")
@roles_required("admin", "doctor")
def list_patients():
    store = get_store()
    user = current_user()
    patients = store.read("patients")

    if user["role"] == "doctor":
        allowed = authorized_patient_ids(store, current_doctor()["id"], PATIENT_VIEW_STATUSES)
        patients = [p for p in patients if p["id"] in allowed]
    else:
        flag = request.args.get("is_active")
        if flag in ("true", "false"):
            patients = [p for p in patients if p["is_active"] == (flag == "true")]

    query = request.args.get("q", "").strip().lower()
    if query:
        patients = [
            p
            for p in patients
            if query in p["full_name"].lower()
            or query in p["email"].lower()
            or query in p.get("phone", "")
        ]
    patients.sort(key=lambda p: p["full_name"].lower())
    page, meta = paginate(patients)
    return success([patient_view(p) for p in page], meta=meta)


def _load_authorized_patient(store, patient_id):
    """Return the patient if the current user may see it; otherwise raise 403/404."""
    user = current_user()
    if user["role"] == "patient":
        if patient_id != current_patient()["id"]:
            raise Forbidden("You can only access your own information.")
    patient = store.get("patients", patient_id)
    if not patient:
        raise NotFound("Patient not found.")
    if user["role"] == "doctor" and not doctor_can_view_patient(store, current_doctor()["id"], patient_id):
        raise Forbidden("This patient has no appointment with you.")
    return patient


@bp.get("/<patient_id>")
@auth_required
def get_patient(patient_id):
    return success(patient_view(_load_authorized_patient(get_store(), patient_id)))


@bp.post("")
@roles_required("admin")
def create_patient():
    store = get_store()
    data = get_json_body()
    v = _profile_validator(data, partial=False, admin=True)
    v.email("email")
    v.password("password")
    clean = v.validate()
    _, patient = create_patient_account(store, **clean)
    log_activity(store, current_user(), "patient.create", "patient", patient["id"], patient["full_name"])
    return success(patient_view(patient), "Patient created.", 201)


@bp.put("/<patient_id>")
@roles_required("admin", "patient")
def update_patient(patient_id):
    store = get_store()
    user = current_user()
    admin = user["role"] == "admin"
    if not admin and patient_id != current_patient()["id"]:
        raise Forbidden("You can only update your own profile.")
    patient = store.get("patients", patient_id)
    if not patient:
        raise NotFound("Patient not found.")

    data = get_json_body()
    if not admin:
        locked = set(data) & {"date_of_birth", "gender", "email", "is_active", "user_id"}
        if locked:
            raise Forbidden("These fields can only be changed by an administrator: " + ", ".join(sorted(locked)) + ".")
    changes = _profile_validator(data, partial=True, admin=admin).validate()

    updated = store.update("patients", patient_id, changes)
    if "full_name" in changes:
        store.update("users", patient["user_id"], {"full_name": changes["full_name"]})
    if admin:
        log_activity(store, user, "patient.update", "patient", patient_id, updated["full_name"])
    return success(patient_view(updated), "Profile updated.")


def _set_status(patient_id, active):
    store = get_store()
    patient = store.get("patients", patient_id)
    if not patient:
        raise NotFound("Patient not found.")
    set_account_active(store, patient["user_id"], active)
    cancelled = 0
    if not active:
        cancelled = cancel_future_appointments(
            store, patient_id=patient_id, reason="The patient account was deactivated."
        )
    action = "patient.activate" if active else "patient.deactivate"
    log_activity(store, current_user(), action, "patient", patient_id, patient["full_name"])
    data = patient_view(store.get("patients", patient_id))
    data["cancelled_appointments"] = cancelled
    return data


@bp.patch("/<patient_id>/status")
@roles_required("admin")
def update_patient_status(patient_id):
    v = Validator(get_json_body())
    v.boolean("is_active")
    return success(_set_status(patient_id, v.validate()["is_active"]), "Patient status updated.")


@bp.delete("/<patient_id>")
@roles_required("admin")
def delete_patient(patient_id):
    """Medical history must be kept, so DELETE deactivates the patient instead of erasing data."""
    return success(_set_status(patient_id, False), "Patient deactivated.")
