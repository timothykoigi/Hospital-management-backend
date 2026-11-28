"""Rules about which doctor may see which patient."""
from app.models.constants import CLINICAL_STATUSES, PATIENT_VIEW_STATUSES


def authorized_patient_ids(store, doctor_id, statuses):
    """Patients who have (at least one) appointment with this doctor in the given statuses."""
    return {
        a["patient_id"]
        for a in store.read("appointments")
        if a["doctor_id"] == doctor_id and a["status"] in statuses
    }


def doctor_can_view_patient(store, doctor_id, patient_id):
    return patient_id in authorized_patient_ids(store, doctor_id, PATIENT_VIEW_STATUSES)


def doctor_has_clinical_access(store, doctor_id, patient_id):
    return patient_id in authorized_patient_ids(store, doctor_id, CLINICAL_STATUSES)
