"""Doctor management and browsing."""
from datetime import date, datetime

from flask import Blueprint, current_app, request

from app.models.serializers import doctor_view, index_by_id
from app.services.activity_service import log_activity
from app.services.appointment_service import (
    ACTIVE_STATUSES,
    cancel_future_appointments,
    slot_times,
    to_minutes,
)
from app.services.json_storage import get_store
from app.services.user_service import create_doctor_account, set_account_active
from app.utils.decorators import auth_required, current_user, roles_required
from app.utils.errors import Forbidden, NotFound, ValidationError
from app.utils.responses import paginate, success
from app.utils.validators import Validator, get_json_body

bp = Blueprint("doctors", __name__, url_prefix="/api/doctors")

SELF_EDITABLE = {"phone", "bio"}


def _department_errors(store, department_id, speciality):
    """Return a dict of field errors (empty when everything is fine)."""
    department = store.get("departments", department_id)
    if not department or not department["is_active"]:
        return {"department_id": "Department not found or inactive."}
    if speciality is not None and department["specialities"] and speciality not in department["specialities"]:
        return {"speciality": "Choose one of: " + ", ".join(department["specialities"]) + "."}
    return {}


def _schedule_errors(start, end):
    duration = current_app.config["APPOINTMENT_DURATION_MINUTES"]
    if to_minutes(end) - to_minutes(start) < duration:
        return {"work_end": f"Working hours must allow at least one {duration}-minute slot."}
    return {}


def _is_own_profile(user, doctor):
    return user["role"] == "doctor" and doctor["user_id"] == user["id"]


def _load_visible_doctor(store, doctor_id):
    doctor = store.get("doctors", doctor_id)
    user = current_user()
    if not doctor or (not doctor["is_active"] and user["role"] != "admin"):
        raise NotFound("Doctor not found.")
    return doctor


@bp.get("")
@auth_required
def list_doctors():
    store = get_store()
    user = current_user()
    admin = user["role"] == "admin"
    departments = index_by_id(store, "departments")
    doctors = store.read("doctors")

    if admin:
        flag = request.args.get("is_active")
        if flag in ("true", "false"):
            doctors = [d for d in doctors if d["is_active"] == (flag == "true")]
    else:
        doctors = [d for d in doctors if d["is_active"]]

    department_id = request.args.get("department_id")
    if department_id:
        doctors = [d for d in doctors if d["department_id"] == department_id]
    speciality = request.args.get("speciality", "").strip().lower()
    if speciality:
        doctors = [d for d in doctors if d["speciality"].lower() == speciality]
    query = request.args.get("q", "").strip().lower()
    if query:
        doctors = [
            d
            for d in doctors
            if query in d["full_name"].lower()
            or query in d["speciality"].lower()
            or query in departments.get(d["department_id"], {}).get("name", "").lower()
        ]

    doctors.sort(key=lambda d: d["full_name"].lower())
    page, meta = paginate(doctors)
    return success([doctor_view(d, departments, private=admin) for d in page], meta=meta)


@bp.get("/<doctor_id>")
@auth_required
def get_doctor(doctor_id):
    store = get_store()
    doctor = _load_visible_doctor(store, doctor_id)
    user = current_user()
    private = user["role"] == "admin" or _is_own_profile(user, doctor)
    return success(doctor_view(doctor, index_by_id(store, "departments"), private=private))


@bp.get("/<doctor_id>/availability")
@auth_required
def doctor_availability(doctor_id):
    """Free and booked slots for one day: GET /api/doctors/<id>/availability?date=YYYY-MM-DD"""
    store = get_store()
    doctor = _load_visible_doctor(store, doctor_id)
    v = Validator({"date": request.args.get("date", "")})
    v.date("date")
    day = v.validate()["date"]
    parsed = date.fromisoformat(day)
    duration = current_app.config["APPOINTMENT_DURATION_MINUTES"]

    slots = []
    if parsed.weekday() in doctor["available_days"]:
        booked = [
            a
            for a in store.read("appointments")
            if a["doctor_id"] == doctor_id and a["appointment_date"] == day and a["status"] in ACTIVE_STATUSES
        ]
        now = datetime.now()
        for slot in slot_times(doctor, duration):
            taken = any(abs(to_minutes(a["appointment_time"]) - to_minutes(slot)) < duration for a in booked)
            in_past = datetime.strptime(f"{day} {slot}", "%Y-%m-%d %H:%M") <= now
            slots.append({"time": slot, "available": not taken and not in_past})
    return success(
        {
            "doctor_id": doctor_id,
            "date": day,
            "works_this_day": parsed.weekday() in doctor["available_days"],
            "slot_minutes": duration,
            "slots": slots,
        }
    )


@bp.post("")
@roles_required("admin")
def create_doctor():
    store = get_store()
    v = Validator(get_json_body())
    v.text("full_name", min_length=2, max_length=100)
    v.email("email")
    v.password("password")
    v.phone("phone", required=False)
    v.text("department_id", max_length=50)
    v.text("speciality", max_length=100)
    v.text("bio", required=False, max_length=1000)
    v.integer("years_experience", minimum=0, maximum=60)
    v.number("consultation_fee", minimum=0, maximum=100000)
    v.weekdays("available_days")
    v.time("work_start", required=False)
    v.time("work_end", required=False)
    clean = v.validate()
    errors = _department_errors(store, clean["department_id"], clean["speciality"])
    errors.update(_schedule_errors(clean.get("work_start", "09:00"), clean.get("work_end", "17:00")))
    if errors:
        raise ValidationError(errors)

    _, doctor = create_doctor_account(store, **clean)
    log_activity(store, current_user(), "doctor.create", "doctor", doctor["id"], doctor["full_name"])
    return success(doctor_view(doctor, index_by_id(store, "departments"), private=True), "Doctor created.", 201)


@bp.put("/<doctor_id>")
@auth_required
def update_doctor(doctor_id):
    store = get_store()
    user = current_user()
    doctor = store.get("doctors", doctor_id)
    if not doctor:
        raise NotFound("Doctor not found.")
    data = get_json_body()

    if user["role"] == "admin":
        pass
    elif _is_own_profile(user, doctor):
        extra = set(data) - SELF_EDITABLE
        if extra:
            raise Forbidden("You can only update your own phone number and bio.")
    else:
        raise Forbidden()

    v = Validator(data, partial=True)
    v.phone("phone", required=False)
    v.text("bio", required=False, max_length=1000)
    if user["role"] == "admin":
        v.text("full_name", min_length=2, max_length=100)
        v.text("department_id", max_length=50)
        v.text("speciality", max_length=100)
        v.integer("years_experience", minimum=0, maximum=60)
        v.number("consultation_fee", minimum=0, maximum=100000)
        v.weekdays("available_days")
        v.time("work_start")
        v.time("work_end")
    changes = v.validate()

    if user["role"] == "admin":
        department_id = changes.get("department_id", doctor["department_id"])
        speciality = changes.get("speciality", doctor["speciality"])
        errors = {}
        if "department_id" in changes or "speciality" in changes:
            errors.update(_department_errors(store, department_id, speciality))
        errors.update(
            _schedule_errors(
                changes.get("work_start", doctor["work_start"]), changes.get("work_end", doctor["work_end"])
            )
        )
        if errors:
            raise ValidationError(errors)

    updated = store.update("doctors", doctor_id, changes)
    if "full_name" in changes:
        store.update("users", doctor["user_id"], {"full_name": changes["full_name"]})
    if user["role"] == "admin":
        log_activity(store, user, "doctor.update", "doctor", doctor_id, updated["full_name"])
    return success(
        doctor_view(updated, index_by_id(store, "departments"), private=True), "Doctor updated."
    )


def _set_status(doctor_id, active):
    store = get_store()
    doctor = store.get("doctors", doctor_id)
    if not doctor:
        raise NotFound("Doctor not found.")
    set_account_active(store, doctor["user_id"], active)
    cancelled = 0
    if not active:
        cancelled = cancel_future_appointments(
            store, doctor_id=doctor_id, reason="The doctor is no longer available."
        )
    action = "doctor.activate" if active else "doctor.deactivate"
    log_activity(store, current_user(), action, "doctor", doctor_id, doctor["full_name"])
    updated = store.get("doctors", doctor_id)
    data = doctor_view(updated, index_by_id(store, "departments"), private=True)
    data["cancelled_appointments"] = cancelled
    return data


@bp.patch("/<doctor_id>/status")
@roles_required("admin")
def update_doctor_status(doctor_id):
    v = Validator(get_json_body())
    v.boolean("is_active")
    active = v.validate()["is_active"]
    return success(_set_status(doctor_id, active), "Doctor status updated.")


@bp.delete("/<doctor_id>")
@roles_required("admin")
def delete_doctor(doctor_id):
    """Medical history must be kept, so DELETE deactivates the doctor instead of erasing data."""
    return success(_set_status(doctor_id, False), "Doctor deactivated.")
