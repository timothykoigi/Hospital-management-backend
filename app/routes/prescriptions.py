"""Prescriptions. Created by doctors; readable by the issuing doctor, authorised doctors and the patient."""
from flask import Blueprint, request

from app.models.constants import CLINICAL_STATUSES
from app.models.serializers import prescription_views
from app.services.access_control import authorized_patient_ids, doctor_has_clinical_access
from app.services.json_storage import get_store
from app.utils.decorators import current_doctor, current_patient, current_user, roles_required
from app.utils.errors import Forbidden, NotFound, ValidationError
from app.utils.helpers import new_id, now_iso
from app.utils.responses import paginate, success
from app.utils.validators import Validator, get_json_body

bp = Blueprint("prescriptions", __name__, url_prefix="/api/prescriptions")


def _can_view(store, user, item):
    if user["role"] == "patient":
        return item["patient_id"] == current_patient()["id"]
    doctor_id = current_doctor()["id"]
    return item["doctor_id"] == doctor_id or doctor_has_clinical_access(store, doctor_id, item["patient_id"])


@bp.get("")
@roles_required("doctor", "patient")
def list_prescriptions():
    store = get_store()
    user = current_user()
    items = store.read("prescriptions")

    if user["role"] == "patient":
        me = current_patient()["id"]
        items = [p for p in items if p["patient_id"] == me]
    else:
        doctor_id = current_doctor()["id"]
        allowed = authorized_patient_ids(store, doctor_id, CLINICAL_STATUSES)
        items = [p for p in items if p["doctor_id"] == doctor_id or p["patient_id"] in allowed]
        patient_id = request.args.get("patient_id")
        if patient_id:
            items = [p for p in items if p["patient_id"] == patient_id]

    query = request.args.get("q", "").strip().lower()
    if query:
        patients = {p["id"]: p["full_name"].lower() for p in store.read("patients")}
        items = [
            p for p in items if query in p["medication_name"].lower() or query in patients.get(p["patient_id"], "")
        ]
    items.sort(key=lambda p: p["created_at"], reverse=True)
    page, meta = paginate(items)
    return success(prescription_views(store, page), meta=meta)


@bp.get("/<prescription_id>")
@roles_required("doctor", "patient")
def get_prescription(prescription_id):
    store = get_store()
    item = store.get("prescriptions", prescription_id)
    if not item:
        raise NotFound("Prescription not found.")
    if not _can_view(store, current_user(), item):
        raise Forbidden("You are not authorised to view this prescription.")
    return success(prescription_views(store, [item])[0])


@bp.post("")
@roles_required("doctor")
def create_prescription():
    store = get_store()
    doctor = current_doctor()
    v = Validator(get_json_body())
    v.text("patient_id", max_length=50)
    v.text("appointment_id", required=False, max_length=50)
    v.text("medication_name", min_length=2, max_length=150)
    v.text("dosage", max_length=100)
    v.text("frequency", max_length=100)
    v.text("duration", max_length=100)
    v.text("instructions", required=False, max_length=1000)
    clean = v.validate()

    if not store.get("patients", clean["patient_id"]):
        raise NotFound("Patient not found.")
    if not doctor_has_clinical_access(store, doctor["id"], clean["patient_id"]):
        raise Forbidden("You can only prescribe for patients with an approved or completed appointment with you.")
    if clean.get("appointment_id"):
        appt = store.get("appointments", clean["appointment_id"])
        if not appt or appt["doctor_id"] != doctor["id"] or appt["patient_id"] != clean["patient_id"]:
            raise ValidationError({"appointment_id": "No matching appointment between this doctor and patient."})

    prescription = {
        "id": new_id("rx"),
        "patient_id": clean["patient_id"],
        "doctor_id": doctor["id"],
        "appointment_id": clean.get("appointment_id") or None,
        "medication_name": clean["medication_name"],
        "dosage": clean["dosage"],
        "frequency": clean["frequency"],
        "duration": clean["duration"],
        "instructions": clean.get("instructions", ""),
        "created_at": now_iso(),
    }
    store.insert("prescriptions", prescription)
    return success(prescription_views(store, [prescription])[0], "Prescription created.", 201)
