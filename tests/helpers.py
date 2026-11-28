"""Shared constants and helper functions for the tests."""
from datetime import date, timedelta

PASSWORD = "TestPass123"
ADMIN = "admin@hms-demo.example"
AMINA = "amina.njoroge@hms-demo.example"      # cardiology, Mon-Fri 08:00-16:00
DANIEL = "daniel.okafor@hms-demo.example"     # paediatrics
GRACE = "grace.wanjiru@patients.example"      # has completed + upcoming visits with Amina
SAMUEL = "samuel.kamau@patients.example"      # patient of Daniel
LAYLA = "layla.hassan@patients.example"


def login_headers(client, email, password=PASSWORD):
    response = client.post("/api/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.get_json()
    return {"Authorization": "Bearer " + response.get_json()["data"]["token"]}


def profile(app, email):
    """Doctor or patient record for an email address (read straight from the store)."""
    store = app.extensions["store"]
    for collection in ("doctors", "patients"):
        for record in store.read(collection):
            if record["email"] == email:
                return record
    raise AssertionError(f"No profile for {email}")


def next_workday(doctor, min_days=12):
    """A date (ISO string) at least `min_days` away on which the doctor works."""
    day = date.today() + timedelta(days=min_days)
    while day.weekday() not in doctor["available_days"]:
        day += timedelta(days=1)
    return day.isoformat()


def next_weekday_number(weekday, min_days=12):
    day = date.today() + timedelta(days=min_days)
    while day.weekday() != weekday:
        day += timedelta(days=1)
    return day.isoformat()
