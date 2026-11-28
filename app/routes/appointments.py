"""Appointment booking, listing, approval, status updates and cancellation."""
from datetime import datetime, timedelta

from flask import Blueprint, current_app, request

from app.models.constants import APPOINTMENT_STATUSES
from app.models.serializers import appointment_views
from app.services.activity_service import log_activity
from app.services.appointment_service import (
    appointment_datetime,
    change_status,
    create_appointment,
    validate_slot,
)
from app.services.json_storage import get_store
from app.utils.decorators import auth_required, current_doctor, current_patient, current_user, roles_required
from app.utils.errors import Conflict, Forbidden, NotFound, ValidationError
from app.utils.responses import paginate, success
from app.utils.validators import DATE_RE, Validator, get_json_body

bp = Blueprint("appointments", __name__, url_prefix="/api/appointments")


def _own_profile_id(user):
    if user["role"] == "doctor":
        return current_doctor()["id"]
    if user["role"] == "patient":
        return current_patient()["id"]
    return None


def _load_authorized(store, appointment_id):
    """Fetch an appointment the current user is allowed to touch (else 403 / 404)."""
    user = current_user()
    appt = store.get("appointments", appointment_id)
    if appt is None:
        raise NotFound("Appointment not found.")
    if user["role"] == "doctor" and appt["doctor_id"] != current_doctor()["id"]:
        raise Forbidden("This appointment is not assigned to you.")
    if user["role"] == "patient" and appt["patient_id"] != current_patient()["id"]:
        raise Forbidden("You can only access your own appointments.")
    return appt


@bp.get("")
@auth_required
def list_appointments():
    store = get_store()
    user = current_user()
    appointments = store.read("appointments")

    if user["role"] == "patient":
        me = current_patient()["id"]
        appointments = [a for a in appointments if a["patient_id"] == me]
    elif user["role"] == "doctor":
        me = current_doctor()["id"]
        appointments = [a for a in appointments if a["doctor_id"] == me]

    status = request.args.get("status", "").strip().lower()
    if status:
        if status not in APPOINTMENT_STATUSES:
            raise ValidationError({"status": "Must be one of: " + ", ".join(APPOINTMENT_STATUSES) + "."})
        appointments = [a for a in appointments if a["status"] == status]

    for arg, key in (("doctor_id", "doctor_id"), ("patient_id", "patient_id")):
        value = request.args.get(arg)
        if value:
            appointments = [a for a in appointments if a[key] == value]

    for arg, op in (("date_from", "ge"), ("date_to", "le")):
        value = request.args.get(arg)
        if value:
            if not DATE_RE.match(value):
                raise ValidationError({arg: "Use the format YYYY-MM-DD."})
            if op == "ge":
                appointments = [a for a in appointments if a["appointment_date"] >= value]
            else:
                appointments = [a for a in appointments if a["appointment_date"] <= value]

    when = request.args.get("when", "").strip().lower()
    if when:
        if when not in ("upcoming", "past"):
            raise ValidationError({"when": "Must be 'upcoming' or 'past'."})
        now_key = datetime.now().strftime("%Y-%m-%d %H:%M")
        is_upcoming = lambda a: (
            f"{a['appointment_date']} {a['appointment_time']}" >= now_key
            and a["status"] in ("pending", "approved")
        )
        appointments = [a for a in appointments if is_upcoming(a) == (when == "upcoming")]

    query = request.args.get("q", "").strip().lower()
    if query:
        doctors = {d["id"]: d["full_name"].lower() for d in store.read("doctors")}
        patients = {p["id"]: p["full_name"].lower() for p in store.read("patients")}
        appointments = [
            a
            for a in appointments
            if query in doctors.get(a["doctor_id"], "")
            or query in patients.get(a["patient_id"], "")
            or query in a["reason"].lower()
        ]

    descending = not (when == "upcoming" or request.args.get("sort") == "asc")
    appointments.sort(key=lambda a: (a["appointment_date"], a["appointment_time"]), reverse=descending)
    page, meta = paginate(appointments)
    return success(appointment_views(store, page), meta=meta)


@bp.get("/<appointment_id>")
@auth_required
def get_appointment(appointment_id):
    store = get_store()
    appt = _load_authorized(store, appointment_id)
    return success(appointment_views(store, [appt])[0])


@bp.post("")
@roles_required("patient", "admin")
def book_appointment():
    store = get_store()
    user = current_user()
    admin = user["role"] == "admin"
    v = Validator(get_json_body())
    v.text("doctor_id", max_length=50)
    v.date("appointment_date")
    v.time("appointment_time")
    v.text("reason", min_length=3, max_length=500)
    if admin:
        v.text("patient_id", max_length=50)
        v.text("status", required=False, choices=("pending", "approved"), lower=True)
    clean = v.validate()

    doctor = store.get("doctors", clean["doctor_id"])
    if not doctor or not doctor["is_active"]:
        raise ValidationError({"doctor_id": "Doctor not found or not currently available."})
    if admin:
        patient = store.get("patients", clean["patient_id"])
        if not patient or not patient["is_active"]:
            raise ValidationError({"patient_id": "Patient not found or not active."})
    else:
        patient = current_patient()

    config = current_app.config
    duration = config["APPOINTMENT_DURATION_MINUTES"]
    validate_slot(
        doctor, clean["appointment_date"], clean["appointment_time"], duration, config["MAX_BOOKING_DAYS_AHEAD"]
    )
    appointment = create_appointment(
        store,
        patient=patient,
        doctor=doctor,
        date=clean["appointment_date"],
        time=clean["appointment_time"],
        reason=clean["reason"],
        created_by=user["id"],
        duration=duration,
        status=clean.get("status", "pending"),  # patients can only ever create 'pending'
    )
    if admin:
        log_activity(store, user, "appointment.create", "appointment", appointment["id"], "Booked by administrator")
    return success(appointment_views(store, [appointment])[0], "Appointment requested.", 201)


@bp.patch("/<appointment_id>/status")
@roles_required("doctor", "admin")
def update_status(appointment_id):
    store = get_store()
    user = current_user()
    _load_authorized(store, appointment_id)
    v = Validator(get_json_body())
    v.text("status", choices=APPOINTMENT_STATUSES, lower=True)
    v.text("notes", required=False, max_length=1000)
    clean = v.validate()
    updated = change_status(
        store,
        appointment_id,
        clean["status"],
        actor_role=user["role"],
        notes=clean.get("notes"),
        cancellation_reason=clean.get("notes") if clean["status"] == "cancelled" else None,
    )
    if user["role"] == "admin":
        log_activity(store, user, "appointment.status", "appointment", appointment_id, f"Set to {clean['status']}")
    return success(appointment_views(store, [updated])[0], "Appointment status updated.")


@bp.patch("/<appointment_id>/cancel")
@auth_required
def cancel_appointment(appointment_id):
    store = get_store()
    user = current_user()
    appt = _load_authorized(store, appointment_id)
    data = request.get_json(silent=True) or {}
    v = Validator(data if isinstance(data, dict) else {})
    v.text("reason", required=False, max_length=500)
    clean = v.validate()

    if user["role"] == "patient" and appt["status"] in ("pending", "approved"):
        hours = current_app.config["CANCELLATION_MIN_HOURS"]
        starts = appointment_datetime(appt["appointment_date"], appt["appointment_time"])
        if starts - datetime.now() < timedelta(hours=hours):
            raise Conflict(
                f"Appointments can only be cancelled at least {hours} hours in advance. Please call the hospital.",
                code="cancellation_window_closed",
            )
    updated = change_status(
        store,
        appointment_id,
        "cancelled",
        actor_role=user["role"],
        cancellation_reason=clean.get("reason", ""),
    )
    if user["role"] == "admin":
        log_activity(store, user, "appointment.cancel", "appointment", appointment_id)
    return success(appointment_views(store, [updated])[0], "Appointment cancelled.")
