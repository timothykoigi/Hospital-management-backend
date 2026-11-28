"""Shared constants and allowed values."""

ROLE_ADMIN = "admin"
ROLE_DOCTOR = "doctor"
ROLE_PATIENT = "patient"
ROLES = (ROLE_ADMIN, ROLE_DOCTOR, ROLE_PATIENT)

APPOINTMENT_STATUSES = ("pending", "approved", "completed", "cancelled")

# Allowed status changes: current status -> statuses it may move to.
STATUS_TRANSITIONS = {
    "pending": {"approved", "cancelled"},
    "approved": {"completed", "cancelled"},
    "completed": set(),
    "cancelled": set(),
}

# Appointments in these statuses occupy the doctor's calendar.
ACTIVE_STATUSES = ("pending", "approved", "completed")

# Which appointments make a patient "authorised" for a doctor:
#   demographics (profile) -> any non-cancelled appointment
#   clinical data (records, prescriptions) -> approved or completed appointment
PATIENT_VIEW_STATUSES = ("pending", "approved", "completed")
CLINICAL_STATUSES = ("approved", "completed")

GENDERS = ("female", "male", "other")
BLOOD_GROUPS = ("A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-")
