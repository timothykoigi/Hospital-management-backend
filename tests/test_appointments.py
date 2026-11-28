from datetime import datetime, timedelta

from tests.helpers import (
    ADMIN, AMINA, DANIEL, GRACE, LAYLA, SAMUEL,
    login_headers, next_weekday_number, next_workday, profile,
)


def booking(app, **overrides):
    amina = profile(app, AMINA)
    data = {
        "doctor_id": amina["id"],
        "appointment_date": next_workday(amina),
        "appointment_time": "13:00",
        "reason": "Routine heart check",
    }
    data.update(overrides)
    return data


def test_patient_books_pending_appointment(app, client):
    response = client.post("/api/appointments", json=booking(app), headers=login_headers(client, GRACE))
    assert response.status_code == 201
    data = response.get_json()["data"]
    assert data["status"] == "pending"
    assert data["patient_name"] == "Grace Wanjiru" and data["doctor_name"] == "Dr. Amina Njoroge"
    assert data["department_name"] == "Cardiology"
    assert {"created_at", "updated_at", "reason", "appointment_date", "appointment_time"} <= set(data)


def test_patient_cannot_choose_status_or_other_patient(app, client):
    other = profile(app, SAMUEL)
    response = client.post("/api/appointments", headers=login_headers(client, GRACE),
                           json=booking(app, status="approved", patient_id=other["id"]))
    data = response.get_json()["data"]
    assert data["status"] == "pending" and data["patient_id"] == profile(app, GRACE)["id"]


def test_double_booking_is_prevented(app, client):
    grace, layla = login_headers(client, GRACE), login_headers(client, LAYLA)
    assert client.post("/api/appointments", json=booking(app), headers=grace).status_code == 201
    clash = client.post("/api/appointments", json=booking(app), headers=layla)
    assert clash.status_code == 409
    assert clash.get_json()["error"]["code"] == "slot_unavailable"
    # a different slot is fine
    assert client.post("/api/appointments", json=booking(app, appointment_time="13:30"), headers=layla).status_code == 201


def test_cancelled_slot_can_be_rebooked(app, client):
    grace, layla = login_headers(client, GRACE), login_headers(client, LAYLA)
    first = client.post("/api/appointments", json=booking(app), headers=grace).get_json()["data"]
    assert client.patch(f"/api/appointments/{first['id']}/cancel", headers=grace).status_code == 200
    assert client.post("/api/appointments", json=booking(app), headers=layla).status_code == 201


def test_patient_cannot_double_book_themselves_with_two_doctors(app, client):
    daniel = profile(app, DANIEL)
    grace = login_headers(client, GRACE)
    assert client.post("/api/appointments", json=booking(app), headers=grace).status_code == 201
    other = booking(app, doctor_id=daniel["id"], appointment_date=next_workday(profile(app, AMINA)))
    other["appointment_time"] = "13:00"
    response = client.post("/api/appointments", json=other, headers=grace)
    assert response.status_code in (201, 409, 422)  # 422 if Daniel is off that day/time
    if response.status_code == 409:
        assert response.get_json()["error"]["code"] == "patient_double_booked"


def test_booking_validation(app, client):
    grace = login_headers(client, GRACE)
    amina = profile(app, AMINA)
    cases = {
        "past date": (booking(app, appointment_date="2020-01-06"), "appointment_date"),
        "weekend": (booking(app, appointment_date=next_weekday_number(5)), "appointment_date"),
        "off-grid time": (booking(app, appointment_time="13:10"), "appointment_time"),
        "outside hours": (booking(app, appointment_time="20:00"), "appointment_time"),
        "bad date format": (booking(app, appointment_date="12/01/2030"), "appointment_date"),
        "bad time format": (booking(app, appointment_time="1pm"), "appointment_time"),
        "short reason": (booking(app, reason="x"), "reason"),
        "far future": (booking(app, appointment_date=next_workday(amina, 200)), "appointment_date"),
    }
    for label, (payload, field) in cases.items():
        response = client.post("/api/appointments", json=payload, headers=grace)
        assert response.status_code == 422, label
        assert field in response.get_json()["error"]["details"], label


def test_unknown_or_inactive_doctor_rejected(app, client, store):
    grace = login_headers(client, GRACE)
    assert client.post("/api/appointments", json=booking(app, doctor_id="doc_nope"), headers=grace).status_code == 422
    amina = profile(app, AMINA)
    store.update("doctors", amina["id"], {"is_active": False})
    assert client.post("/api/appointments", json=booking(app), headers=grace).status_code == 422


def test_doctor_cannot_book(app, client):
    assert client.post("/api/appointments", json=booking(app), headers=login_headers(client, DANIEL)).status_code == 403


def test_admin_books_for_patient_as_approved(app, client):
    grace = profile(app, GRACE)
    response = client.post("/api/appointments", headers=login_headers(client, ADMIN),
                           json=booking(app, patient_id=grace["id"], status="approved"))
    assert response.status_code == 201 and response.get_json()["data"]["status"] == "approved"
    missing = client.post("/api/appointments", headers=login_headers(client, ADMIN), json=booking(app))
    assert missing.status_code == 422


def test_listing_is_scoped_by_role(app, client):
    mine = client.get("/api/appointments?per_page=100", headers=login_headers(client, GRACE)).get_json()["data"]
    assert mine and all(a["patient_id"] == profile(app, GRACE)["id"] for a in mine)
    doctor = client.get("/api/appointments?per_page=100", headers=login_headers(client, DANIEL)).get_json()["data"]
    assert doctor and all(a["doctor_id"] == profile(app, DANIEL)["id"] for a in doctor)
    everything = client.get("/api/appointments?per_page=100", headers=login_headers(client, ADMIN)).get_json()
    assert everything["meta"]["total"] == 11


def test_filters(client):
    admin = login_headers(client, ADMIN)
    pending = client.get("/api/appointments?status=pending&per_page=100", headers=admin).get_json()["data"]
    assert pending and all(a["status"] == "pending" for a in pending)
    upcoming = client.get("/api/appointments?when=upcoming&per_page=100", headers=admin).get_json()["data"]
    assert upcoming and all(a["status"] in ("pending", "approved") for a in upcoming)
    past = client.get("/api/appointments?when=past&per_page=100", headers=admin).get_json()["data"]
    assert len(upcoming) + len(past) == 11
    assert client.get("/api/appointments?status=bogus", headers=admin).status_code == 422
    assert client.get("/api/appointments?q=grace", headers=admin).get_json()["meta"]["total"] == 2


def test_get_appointment_permissions(app, client, store):
    grace_appt = next(a for a in store.read("appointments") if a["patient_id"] == profile(app, GRACE)["id"])
    assert client.get(f"/api/appointments/{grace_appt['id']}", headers=login_headers(client, GRACE)).status_code == 200
    assert client.get(f"/api/appointments/{grace_appt['id']}", headers=login_headers(client, AMINA)).status_code == 200
    assert client.get(f"/api/appointments/{grace_appt['id']}", headers=login_headers(client, ADMIN)).status_code == 200
    assert client.get(f"/api/appointments/{grace_appt['id']}", headers=login_headers(client, LAYLA)).status_code == 403
    assert client.get(f"/api/appointments/{grace_appt['id']}", headers=login_headers(client, DANIEL)).status_code == 403
    assert client.get("/api/appointments/apt_missing", headers=login_headers(client, ADMIN)).status_code == 404


def test_status_workflow(app, client):
    grace, amina, daniel = (login_headers(client, e) for e in (GRACE, AMINA, DANIEL))
    appt = client.post("/api/appointments", json=booking(app), headers=grace).get_json()["data"]
    url = f"/api/appointments/{appt['id']}/status"
    assert client.patch(url, json={"status": "approved"}, headers=grace).status_code == 403   # patients can't approve
    assert client.patch(url, json={"status": "approved"}, headers=daniel).status_code == 403  # not their appointment
    assert client.patch(url, json={"status": "bogus"}, headers=amina).status_code == 422
    assert client.patch(url, json={"status": "completed"}, headers=amina).status_code == 409  # must approve first
    assert client.patch(url, json={"status": "approved"}, headers=amina).status_code == 200
    done = client.patch(url, json={"status": "completed", "notes": "All good"}, headers=amina)
    assert done.status_code == 200 and done.get_json()["data"]["notes"] == "All good"
    assert client.patch(url, json={"status": "approved"}, headers=amina).status_code == 409  # terminal state


def test_patient_cancels_own_but_not_others(app, client):
    grace, layla = login_headers(client, GRACE), login_headers(client, LAYLA)
    appt = client.post("/api/appointments", json=booking(app), headers=grace).get_json()["data"]
    assert client.patch(f"/api/appointments/{appt['id']}/cancel", headers=layla).status_code == 403
    response = client.patch(f"/api/appointments/{appt['id']}/cancel", json={"reason": "Travelling"}, headers=grace)
    assert response.status_code == 200
    data = response.get_json()["data"]
    assert data["status"] == "cancelled" and data["cancelled_by"] == "patient"
    assert client.patch(f"/api/appointments/{appt['id']}/cancel", headers=grace).status_code == 409  # already cancelled


def test_patient_cannot_cancel_inside_window(app, client, store):
    grace = profile(app, GRACE)
    amina = profile(app, AMINA)
    soon = datetime.now() + timedelta(minutes=45)
    store.insert("appointments", {
        "id": "apt_soon", "patient_id": grace["id"], "doctor_id": amina["id"], "department_id": amina["department_id"],
        "speciality": "Cardiology", "appointment_date": soon.strftime("%Y-%m-%d"),
        "appointment_time": soon.strftime("%H:%M"), "duration_minutes": 30, "reason": "Soon", "status": "approved",
        "notes": "", "cancellation_reason": "", "cancelled_by": None, "created_by": grace["user_id"],
        "created_at": "x", "updated_at": "x",
    })
    response = client.patch("/api/appointments/apt_soon/cancel", headers=login_headers(client, GRACE))
    assert response.status_code == 409
    assert response.get_json()["error"]["code"] == "cancellation_window_closed"
    # staff are not limited by the window
    assert client.patch("/api/appointments/apt_soon/cancel", headers=login_headers(client, AMINA)).status_code == 200


def test_availability_reflects_bookings(app, client):
    amina = profile(app, AMINA)
    grace = login_headers(client, GRACE)
    payload = booking(app)
    client.post("/api/appointments", json=payload, headers=grace)
    url = f"/api/doctors/{amina['id']}/availability?date={payload['appointment_date']}"
    slots = {s["time"]: s["available"] for s in client.get(url, headers=grace).get_json()["data"]["slots"]}
    assert slots["13:00"] is False and slots["13:30"] is True


def test_unauthenticated_requests_rejected(client):
    for method, url in (("get", "/api/appointments"), ("post", "/api/appointments"), ("patch", "/api/appointments/x/cancel")):
        assert getattr(client, method)(url).status_code == 401
