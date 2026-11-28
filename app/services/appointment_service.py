"""Appointment business rules: slots, overlap checks, status changes, bulk cancellation."""
from datetime import datetime, timedelta

from app.models.constants import ACTIVE_STATUSES, STATUS_TRANSITIONS
from app.utils.errors import Conflict, NotFound, ValidationError
from app.utils.helpers import new_id, now_iso


def to_minutes(hhmm):
    hours, minutes = hhmm.split(":")
    return int(hours) * 60 + int(minutes)


def to_hhmm(total_minutes):
    return f"{total_minutes // 60:02d}:{total_minutes % 60:02d}"


def appointment_datetime(date_str, time_str):
    return datetime.strptime(f"{date_str} {time_str}", "%Y-%m-%d %H:%M")


def slot_times(doctor, duration):
    """All start times on the doctor's slot grid, e.g. ['09:00', '09:30', ...]."""
    start, end = to_minutes(doctor["work_start"]), to_minutes(doctor["work_end"])
    return [to_hhmm(m) for m in range(start, end - duration + 1, duration)]


def validate_slot(doctor, date_str, time_str, duration, max_days_ahead, now=None):
    """Check the requested date/time is in the future and fits the doctor's schedule."""
    now = now or datetime.now()
    when = appointment_datetime(date_str, time_str)
    errors = {}
    if when <= now:
        errors["appointment_date"] = "The appointment must be in the future."
    elif when.date() > (now + timedelta(days=max_days_ahead)).date():
        errors["appointment_date"] = f"Appointments can only be booked {max_days_ahead} days ahead."
    elif when.weekday() not in doctor["available_days"]:
        errors["appointment_date"] = "The doctor does not work on this day."
    if time_str not in slot_times(doctor, duration):
        errors["appointment_time"] = (
            f"Choose a {duration}-minute slot between {doctor['work_start']} and {doctor['work_end']}."
        )
    if errors:
        raise ValidationError(errors)


def find_conflict(appointments, *, date, time, duration, doctor_id=None, patient_id=None, exclude_id=None):
    """Return the first active appointment that overlaps [time, time + duration)."""
    for appt in appointments:
        if appt["id"] == exclude_id or appt["status"] not in ACTIVE_STATUSES:
            continue
        if appt["appointment_date"] != date:
            continue
        if doctor_id and appt["doctor_id"] != doctor_id:
            continue
        if patient_id and appt["patient_id"] != patient_id:
            continue
        if abs(to_minutes(appt["appointment_time"]) - to_minutes(time)) < duration:
            return appt
    return None


def create_appointment(store, *, patient, doctor, date, time, reason, created_by, duration, status="pending"):
    """Insert an appointment. The overlap check and the insert share one file lock, so two
    simultaneous requests cannot both book the same slot."""
    stamp = now_iso()
    record = {
        "id": new_id("apt"),
        "patient_id": patient["id"],
        "doctor_id": doctor["id"],
        "department_id": doctor["department_id"],
        "speciality": doctor["speciality"],
        "appointment_date": date,
        "appointment_time": time,
        "duration_minutes": duration,
        "reason": reason,
        "status": status,
        "notes": "",
        "cancellation_reason": "",
        "cancelled_by": None,
        "created_by": created_by,
        "created_at": stamp,
        "updated_at": stamp,
    }
    with store.transaction("appointments") as appointments:
        if find_conflict(appointments, date=date, time=time, duration=duration, doctor_id=doctor["id"]):
            raise Conflict(
                "This doctor already has an appointment that overlaps with the requested time.",
                code="slot_unavailable",
            )
        if find_conflict(appointments, date=date, time=time, duration=duration, patient_id=patient["id"]):
            raise Conflict(
                "The patient already has an appointment at this time.",
                code="patient_double_booked",
            )
        appointments.append(record)
    return record


def change_status(store, appointment_id, new_status, *, actor_role, notes=None, cancellation_reason=None):
    with store.transaction("appointments") as appointments:
        appt = next((a for a in appointments if a["id"] == appointment_id), None)
        if appt is None:
            raise NotFound("Appointment not found.")
        if new_status not in STATUS_TRANSITIONS[appt["status"]]:
            raise Conflict(
                f"An appointment that is '{appt['status']}' cannot be changed to '{new_status}'.",
                code="invalid_status_transition",
            )
        appt["status"] = new_status
        appt["updated_at"] = now_iso()
        if notes is not None:
            appt["notes"] = notes
        if new_status == "cancelled":
            appt["cancelled_by"] = actor_role
            appt["cancellation_reason"] = cancellation_reason or ""
        return dict(appt)


def cancel_future_appointments(store, *, doctor_id=None, patient_id=None, reason):
    """Cancel upcoming pending/approved appointments (used when an account is deactivated)."""
    now = datetime.now()
    count = 0
    with store.transaction("appointments") as appointments:
        for appt in appointments:
            if appt["status"] not in ("pending", "approved"):
                continue
            if doctor_id and appt["doctor_id"] != doctor_id:
                continue
            if patient_id and appt["patient_id"] != patient_id:
                continue
            if appointment_datetime(appt["appointment_date"], appt["appointment_time"]) > now:
                appt.update(
                    status="cancelled",
                    cancelled_by="admin",
                    cancellation_reason=reason,
                    updated_at=now_iso(),
                )
                count += 1
    return count
