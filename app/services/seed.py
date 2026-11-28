"""Seed data: an administrator account and optional fictional demonstration data.

IMPORTANT: no password is hard-coded anywhere. Passwords are either supplied by you
(--admin-password / SEED_ADMIN_PASSWORD, --demo-password / SEED_DEMO_PASSWORD) or generated
randomly and printed once. All people, emails and records below are FICTIONAL.
"""
import secrets
import string
from datetime import date, timedelta

from app.services.appointment_service import find_conflict
from app.services.user_service import create_doctor_account, create_patient_account, create_user
from app.utils.helpers import new_id, now_iso
from app.utils.validators import check_password_strength

ADMIN_EMAIL = "admin@hms-demo.example"

DEPARTMENTS = [
    ("Cardiology", "Heart and circulatory conditions.", ["Cardiology", "Interventional Cardiology"]),
    ("Pediatrics", "Healthcare for infants, children and teenagers.", ["Pediatrics", "Neonatology"]),
    ("Dermatology", "Skin, hair and nail conditions.", ["Dermatology"]),
    ("Neurology", "Brain, spine and nervous system.", ["Neurology"]),
    ("General Medicine", "Primary care and general health checks.", ["General Practice", "Internal Medicine"]),
    ("Orthopedics", "Bones, joints and muscles.", ["Orthopedics", "Sports Medicine"]),
]

# (name, email, department, speciality, years, fee, weekdays, start, end, bio)
DOCTORS = [
    ("Dr. Amina Njoroge", "amina.njoroge@hms-demo.example", "Cardiology", "Cardiology", 14, 120,
     [0, 1, 2, 3, 4], "08:00", "16:00", "Cardiologist focused on preventive heart care and hypertension management."),
    ("Dr. Daniel Okafor", "daniel.okafor@hms-demo.example", "Pediatrics", "Pediatrics", 9, 80,
     [0, 1, 2, 3, 4], "08:00", "15:00", "Paediatrician with a gentle approach to childhood illness and vaccinations."),
    ("Dr. Priya Raman", "priya.raman@hms-demo.example", "Dermatology", "Dermatology", 11, 100,
     [0, 1, 2, 3, 4], "09:00", "17:00", "Dermatologist treating eczema, acne and allergic skin conditions."),
    ("Dr. Lucas Meyer", "lucas.meyer@hms-demo.example", "Neurology", "Neurology", 17, 150,
     [0, 2, 4], "10:00", "16:00", "Neurologist specialising in headache disorders and epilepsy."),
    ("Dr. Sofia Mendes", "sofia.mendes@hms-demo.example", "General Medicine", "General Practice", 7, 60,
     [0, 1, 2, 3, 4, 5], "09:00", "17:00", "Family doctor offering check-ups, chronic care and referrals."),
    ("Dr. Kevin Otieno", "kevin.otieno@hms-demo.example", "Orthopedics", "Sports Medicine", 12, 110,
     [0, 1, 2, 3, 4], "09:00", "17:00", "Sports-medicine physician for joint and muscle injuries."),
]

# (name, email, date_of_birth, gender, blood_group, phone)
PATIENTS = [
    ("Grace Wanjiru", "grace.wanjiru@patients.example", "1988-04-12", "female", "O+", "+254700000101"),
    ("Samuel Kamau", "samuel.kamau@patients.example", "2016-09-03", "male", "A+", "+254700000102"),
    ("Layla Hassan", "layla.hassan@patients.example", "1995-01-27", "female", "B+", "+254700000103"),
    ("Peter Mwangi", "peter.mwangi@patients.example", "1972-11-08", "male", "AB-", "+254700000104"),
    ("Chloe Martin", "chloe.martin@patients.example", "2001-06-19", "female", "A-", "+254700000105"),
    ("Joseph Oduya", "joseph.oduya@patients.example", "1964-03-30", "male", "O-", "+254700000106"),
]

# (patient idx, doctor idx, day offset, time, status, reason)
APPOINTMENTS = [
    (0, 0, -21, "09:00", "completed", "Chest discomfort during exercise"),
    (1, 1, -14, "10:30", "completed", "Child fever and cough"),
    (2, 2, -10, "11:00", "completed", "Persistent skin rash"),
    (3, 4, -7, "09:30", "completed", "Annual health check-up"),
    (4, 5, -6, "14:00", "cancelled", "Knee pain after running"),
    (0, 0, 3, "10:00", "approved", "Follow-up on blood pressure"),
    (5, 3, 4, "11:30", "approved", "Recurring headaches"),
    (1, 1, 5, "09:00", "pending", "Vaccination review"),
    (2, 2, 6, "15:00", "pending", "Skin allergy test results"),
    (3, 4, 8, "10:00", "approved", "Seasonal flu symptoms"),
    (4, 5, 9, "13:30", "pending", "Physiotherapy consultation"),
]

# For the first four (completed) appointments: (symptoms, diagnosis, treatment notes)
RECORDS = [
    ("Chest tightness when climbing stairs, mild dizziness.", "Mild hypertension",
     "Lifestyle advice given. Reduce salt intake, daily 30-minute walk. Review blood pressure in 3 weeks."),
    ("Fever for two days, dry cough, reduced appetite.", "Viral upper respiratory infection",
     "Rest, fluids and paracetamol as needed. Return if fever lasts more than 3 more days."),
    ("Itchy red patches on both forearms for two weeks.", "Contact dermatitis",
     "Avoid suspected irritants. Topical corticosteroid for one week. Follow up with allergy testing."),
    ("No complaints. Routine yearly examination.", "Healthy - no abnormal findings",
     "Blood tests requested. Continue current lifestyle and return next year."),
]

# (medication, dosage, frequency, duration, instructions) matching RECORDS above
PRESCRIPTIONS = [
    ("Amlodipine", "5 mg", "Once daily", "30 days", "Take in the morning. Report ankle swelling."),
    ("Paracetamol syrup", "5 ml", "Every 6 hours if needed", "3 days", "Do not exceed 4 doses in 24 hours."),
    ("Hydrocortisone 1% cream", "Thin layer", "Twice daily", "7 days", "Apply to affected skin only."),
    ("Vitamin D3", "1000 IU", "Once daily", "60 days", "Take with a meal."),
]


def generate_password(length=14):
    alphabet = string.ascii_letters + string.digits
    while True:
        candidate = "".join(secrets.choice(alphabet) for _ in range(length))
        if check_password_strength(candidate) is None:
            return candidate


def seed_admin(store, email=ADMIN_EMAIL, password=None, full_name="System Administrator"):
    """Create the administrator if no user with that email exists. Returns (created, password)."""
    existing = [u for u in store.read("users") if u["email"] == email.lower()]
    if existing:
        return False, None
    password = password or generate_password()
    problem = check_password_strength(password)
    if problem:
        raise ValueError(problem)
    create_user(store, email=email, password=password, role="admin", full_name=full_name)
    return True, password


def _workday(doctor_days, start, step):
    day = start
    for _ in range(14):
        if day.weekday() in doctor_days:
            return day
        day += timedelta(days=step)
    return day


def seed_demo(store, password):
    """Insert fictional departments, doctors, patients, appointments, records and prescriptions."""
    if store.read("doctors") or store.read("patients"):
        raise ValueError("Demo data already exists. Use --reset to start again.")
    problem = check_password_strength(password)
    if problem:
        raise ValueError(problem)

    stamp = now_iso()
    departments = {}
    for name, description, specialities in DEPARTMENTS:
        record = {
            "id": new_id("dep"), "name": name, "description": description,
            "specialities": specialities, "is_active": True, "created_at": stamp, "updated_at": stamp,
        }
        store.insert("departments", record)
        departments[name] = record

    doctors = []
    for name, email, dept, speciality, years, fee, days, start, end, bio in DOCTORS:
        _, doctor = create_doctor_account(
            store, password=password, full_name=name, email=email, phone="+254711000000",
            department_id=departments[dept]["id"], speciality=speciality, years_experience=years,
            consultation_fee=fee, available_days=days, work_start=start, work_end=end, bio=bio,
        )
        doctors.append(doctor)

    patients = []
    for name, email, dob, gender, blood, phone in PATIENTS:
        _, patient = create_patient_account(
            store, password=password, full_name=name, email=email, date_of_birth=dob,
            gender=gender, blood_group=blood, phone=phone, address="Fictional Street 1, Sample City",
            emergency_contact_name="Emergency Contact", emergency_contact_phone="+254722000000",
        )
        patients.append(patient)

    appointments = []
    for p_idx, d_idx, offset, time, status, reason in APPOINTMENTS:
        doctor, patient = doctors[d_idx], patients[p_idx]
        target = date.today() + timedelta(days=offset)
        day = _workday(doctor["available_days"], target, -1 if offset < 0 else 1)
        if find_conflict(appointments, date=day.isoformat(), time=time, duration=30, doctor_id=doctor["id"]):
            raise RuntimeError("Seed data produced an overlapping appointment")
        appointments.append({
            "id": new_id("apt"), "patient_id": patient["id"], "doctor_id": doctor["id"],
            "department_id": doctor["department_id"], "speciality": doctor["speciality"],
            "appointment_date": day.isoformat(), "appointment_time": time, "duration_minutes": 30,
            "reason": reason, "status": status, "notes": "",
            "cancellation_reason": "Patient could not attend" if status == "cancelled" else "",
            "cancelled_by": "patient" if status == "cancelled" else None,
            "created_by": patient["user_id"], "created_at": stamp, "updated_at": stamp,
        })
    store.replace_all("appointments", appointments)

    records, prescriptions = [], []
    for appt, (symptoms, diagnosis, notes), rx in zip(appointments[:4], RECORDS, PRESCRIPTIONS):
        records.append({
            "id": new_id("rec"), "patient_id": appt["patient_id"], "doctor_id": appt["doctor_id"],
            "appointment_id": appt["id"], "visit_date": appt["appointment_date"], "symptoms": symptoms,
            "diagnosis": diagnosis, "treatment_notes": notes, "created_at": stamp, "updated_at": stamp,
        })
        prescriptions.append({
            "id": new_id("rx"), "patient_id": appt["patient_id"], "doctor_id": appt["doctor_id"],
            "appointment_id": appt["id"], "medication_name": rx[0], "dosage": rx[1], "frequency": rx[2],
            "duration": rx[3], "instructions": rx[4], "created_at": stamp,
        })
    store.replace_all("medical_records", records)
    store.replace_all("prescriptions", prescriptions)

    return {
        "doctors": [d["email"] for d in doctors],
        "patients": [p["email"] for p in patients],
        "appointments": len(appointments),
    }
