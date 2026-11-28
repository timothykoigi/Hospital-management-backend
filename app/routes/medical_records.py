"""Medical records. Admins cannot read clinical data; patients see only their own."""
from datetime import date

from flask import Blueprint, request

from app.models.constants import CLINICAL_STATUSES
from app.models.serializers import record_views
from app.services.access_control import authorized_patient_ids, doctor_has_clinical_access
from app.services.json_storage import get_store
from app.utils.decorators import current_doctor, current_patient, current_user, roles_required
from app.utils.errors import Forbidden, NotFound, ValidationError
from app.utils.helpers import new_id, now_iso
from app.utils.responses import paginate, success
from app.utils.validators import DATE_RE, Validator, get_json_body

bp = Blueprint("medical_records", __name__, url_prefix="/api/medical-records")


def _check_appointment_link(store, appointment_id, doctor_id, patient_id):
    appt = store.get("appointments", appointment_id)
    if not appt or appt["doctor_id"] != doctor_id or appt["patient_id"] != patient_id:
        raise ValidationError({"appointment_id": "No matching appointment between this doctor and patient."})
    return appt


def _check_visit_date(value):
    if value > date.today().isoformat():
        raise ValidationError({"visit_date": "The visit date cannot be in the future."})


def _can_view(store, user, record):
    if user["role"] == "patient":
        return record["patient_id"] == current_patient()["id"]
    doctor_id = current_doctor()["id"]
    return record["doctor_id"] == doctor_id or doctor_has_clinical_access(store, doctor_id, record["patient_id"])


@bp.get("")
@roles_required("doctor", "patient")
def list_records():
    store = get_store()
    user = current_user()
    records = store.read("medical_records")

    if user["role"] == "patient":
        me = current_patient()["id"]
        records = [r for r in records if r["patient_id"] == me]
    else:
        doctor_id = current_doctor()["id"]
        allowed = authorized_patient_ids(store, doctor_id, CLINICAL_STATUSES)
        records = [r for r in records if r["doctor_id"] == doctor_id or r["patient_id"] in allowed]
        patient_id = request.args.get("patient_id")
        if patient_id:
            records = [r for r in records if r["patient_id"] == patient_id]

    for arg, op in (("date_from", "ge"), ("date_to", "le")):
        value = request.args.get(arg)
        if value:
            if not DATE_RE.match(value):
                raise ValidationError({arg: "Use the format YYYY-MM-DD."})
            if op == "ge":
                records = [r for r in records if r["visit_date"] >= value]
            else:
                records = [r for r in records if r["visit_date"] <= value]

    query = request.args.get("q", "").strip().lower()
    if query:
        patients = {p["id"]: p["full_name"].lower() for p in store.read("patients")}
        records = [
            r
            for r in records
            if query in r["diagnosis"].lower()
            or query in r["symptoms"].lower()
            or query in patients.get(r["patient_id"], "")
        ]
    records.sort(key=lambda r: r["visit_date"], reverse=True)
    page, meta = paginate(records)
    return success(record_views(store, page), meta=meta)


@bp.get("/<record_id>")
@roles_required("doctor", "patient")
def get_record(record_id):
    store = get_store()
    record = store.get("medical_records", record_id)
    if not record:
        raise NotFound("Medical record not found.")
    if not _can_view(store, current_user(), record):
        raise Forbidden("You are not authorised to view this medical record.")
    return success(record_views(store, [record])[0])


@bp.post("")
@roles_required("doctor")
def create_record():
    store = get_store()
    doctor = current_doctor()
    v = Validator(get_json_body())
    v.text("patient_id", max_length=50)
    v.text("appointment_id", required=False, max_length=50)
    v.date("visit_date", required=False)
    v.text("symptoms", min_length=2, max_length=2000)
    v.text("diagnosis", min_length=2, max_length=1000)
    v.text("treatment_notes", required=False, max_length=4000)
    clean = v.validate()

    if not store.get("patients", clean["patient_id"]):
        raise NotFound("Patient not found.")
    if not doctor_has_clinical_access(store, doctor["id"], clean["patient_id"]):
        raise Forbidden("You can only create records for patients with an approved or completed appointment with you.")

    visit_date = clean.get("visit_date")
    if clean.get("appointment_id"):
        appt = _check_appointment_link(store, clean["appointment_id"], doctor["id"], clean["patient_id"])
        visit_date = visit_date or appt["appointment_date"]
    if not visit_date:
        raise ValidationError({"visit_date": "Provide a visit date or link an appointment."})
    _check_visit_date(visit_date)

    stamp = now_iso()
    record = {
        "id": new_id("rec"),
        "patient_id": clean["patient_id"],
        "doctor_id": doctor["id"],
        "appointment_id": clean.get("appointment_id") or None,
        "visit_date": visit_date,
        "symptoms": clean["symptoms"],
        "diagnosis": clean["diagnosis"],
        "treatment_notes": clean.get("treatment_notes", ""),
        "created_at": stamp,
        "updated_at": stamp,
    }
    store.insert("medical_records", record)
    return success(record_views(store, [record])[0], "Medical record created.", 201)


@bp.put("/<record_id>")
@roles_required("doctor")
def update_record(record_id):
    store = get_store()
    doctor = current_doctor()
    record = store.get("medical_records", record_id)
    if not record:
        raise NotFound("Medical record not found.")
    if record["doctor_id"] != doctor["id"]:
        raise Forbidden("Only the doctor who created a record can edit it.")
    v = Validator(get_json_body(), partial=True)
    v.date("visit_date")
    v.text("symptoms", min_length=2, max_length=2000)
    v.text("diagnosis", min_length=2, max_length=1000)
    v.text("treatment_notes", required=False, max_length=4000)
    changes = v.validate()
    if "visit_date" in changes:
        _check_visit_date(changes["visit_date"])
    updated = store.update("medical_records", record_id, changes)
    return success(record_views(store, [updated])[0], "Medical record updated.")
