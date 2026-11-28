"""Turn stored records into safe API responses.

Everything leaving the API goes through these functions, so password hashes, internal
user links, and session data can never leak by accident.
"""


def index_by_id(store, collection):
    return {record["id"]: record for record in store.read(collection)}


def public_user(user):
    return {
        "id": user["id"],
        "email": user["email"],
        "role": user["role"],
        "full_name": user["full_name"],
        "is_active": user["is_active"],
        "created_at": user["created_at"],
    }


def doctor_view(doctor, departments, private=False):
    department = departments.get(doctor["department_id"])
    view = {
        "id": doctor["id"],
        "full_name": doctor["full_name"],
        "department_id": doctor["department_id"],
        "department_name": department["name"] if department else None,
        "speciality": doctor["speciality"],
        "bio": doctor.get("bio", ""),
        "years_experience": doctor.get("years_experience", 0),
        "consultation_fee": doctor.get("consultation_fee"),
        "available_days": doctor["available_days"],
        "work_start": doctor["work_start"],
        "work_end": doctor["work_end"],
        "is_active": doctor["is_active"],
    }
    if private:
        view.update(
            email=doctor["email"],
            phone=doctor.get("phone", ""),
            created_at=doctor["created_at"],
            updated_at=doctor["updated_at"],
        )
    return view


def patient_view(patient):
    return {
        key: patient.get(key, "")
        for key in (
            "id",
            "full_name",
            "email",
            "phone",
            "date_of_birth",
            "gender",
            "address",
            "blood_group",
            "emergency_contact_name",
            "emergency_contact_phone",
        )
    } | {
        "is_active": patient["is_active"],
        "created_at": patient["created_at"],
        "updated_at": patient["updated_at"],
    }


def department_view(department, doctor_count=None):
    view = {
        "id": department["id"],
        "name": department["name"],
        "description": department.get("description", ""),
        "specialities": department.get("specialities", []),
        "is_active": department["is_active"],
    }
    if doctor_count is not None:
        view["doctor_count"] = doctor_count
    return view


def profile_for_user(store, user):
    """The doctor or patient profile linked to a user account (None for admins)."""
    if user["role"] == "doctor":
        doctor = next((d for d in store.read("doctors") if d["user_id"] == user["id"]), None)
        if doctor:
            return doctor_view(doctor, index_by_id(store, "departments"), private=True)
    elif user["role"] == "patient":
        patient = next((p for p in store.read("patients") if p["user_id"] == user["id"]), None)
        if patient:
            return patient_view(patient)
    return None


def appointment_views(store, appointments):
    doctors = index_by_id(store, "doctors")
    patients = index_by_id(store, "patients")
    departments = index_by_id(store, "departments")
    views = []
    for appt in appointments:
        view = {k: v for k, v in appt.items() if k != "created_by"}
        view["doctor_name"] = doctors.get(appt["doctor_id"], {}).get("full_name")
        view["patient_name"] = patients.get(appt["patient_id"], {}).get("full_name")
        view["department_name"] = departments.get(appt["department_id"], {}).get("name")
        views.append(view)
    return views


def _with_names(store, records):
    doctors = index_by_id(store, "doctors")
    patients = index_by_id(store, "patients")
    views = []
    for record in records:
        view = dict(record)
        view["doctor_name"] = doctors.get(record["doctor_id"], {}).get("full_name")
        view["patient_name"] = patients.get(record["patient_id"], {}).get("full_name")
        views.append(view)
    return views


def record_views(store, records):
    return _with_names(store, records)


def prescription_views(store, prescriptions):
    return _with_names(store, prescriptions)
