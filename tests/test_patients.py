from tests.helpers import ADMIN, AMINA, DANIEL, GRACE, LAYLA, SAMUEL, login_headers, profile


def test_admin_creates_and_lists_patients(client):
    admin = login_headers(client, ADMIN)
    response = client.post("/api/patients", headers=admin, json={
        "full_name": "New Patient", "email": "new.patient@patients.example", "password": "Str0ngPassw0rd",
        "date_of_birth": "1999-12-31", "gender": "other", "blood_group": "A+",
    })
    assert response.status_code == 201
    assert "password" not in response.get_data(as_text=True)
    listing = client.get("/api/patients?q=new.patient", headers=admin).get_json()
    assert listing["meta"]["total"] == 1


def test_patient_validation(client):
    admin = login_headers(client, ADMIN)
    bad = client.post("/api/patients", headers=admin, json={
        "full_name": "X", "email": "bad", "password": "short", "date_of_birth": "2999-01-01", "blood_group": "Z"})
    assert bad.status_code == 422
    assert {"full_name", "email", "password", "date_of_birth", "blood_group"} <= set(bad.get_json()["error"]["details"])


def test_patient_cannot_list_patients(client):
    assert client.get("/api/patients", headers=login_headers(client, GRACE)).status_code == 403


def test_patient_cannot_read_another_patient_by_changing_id(app, client):
    other = profile(app, SAMUEL)
    headers = login_headers(client, GRACE)
    assert client.get(f"/api/patients/{other['id']}", headers=headers).status_code == 403
    assert client.get("/api/patients/pat_doesnotexist", headers=headers).status_code == 403  # no existence leak
    mine = profile(app, GRACE)
    assert client.get(f"/api/patients/{mine['id']}", headers=headers).status_code == 200


def test_doctor_only_sees_their_own_patients(app, client):
    daniel = login_headers(client, DANIEL)
    listed = client.get("/api/patients", headers=daniel).get_json()["data"]
    assert [p["email"] for p in listed] == [SAMUEL]
    assert client.get(f"/api/patients/{profile(app, GRACE)['id']}", headers=daniel).status_code == 403
    assert client.get(f"/api/patients/{profile(app, SAMUEL)['id']}", headers=daniel).status_code == 200
    assert client.get("/api/patients/pat_missing", headers=daniel).status_code == 404


def test_patient_updates_own_profile_only(app, client):
    headers = login_headers(client, GRACE)
    mine, other = profile(app, GRACE), profile(app, SAMUEL)
    ok = client.put(f"/api/patients/{mine['id']}", headers=headers, json={"phone": "+254700999888", "address": "New address"})
    assert ok.status_code == 200 and ok.get_json()["data"]["address"] == "New address"
    assert client.put(f"/api/patients/{other['id']}", headers=headers, json={"phone": "+254700999888"}).status_code == 403
    assert client.put(f"/api/patients/{mine['id']}", headers=headers, json={"date_of_birth": "1970-01-01"}).status_code == 403
    assert client.put(f"/api/patients/{mine['id']}", headers=headers, json={"is_active": False}).status_code == 403
    assert client.put(f"/api/patients/{mine['id']}", headers=headers, json={"phone": "abc"}).status_code == 422


def test_doctor_cannot_update_patient(app, client):
    assert client.put(f"/api/patients/{profile(app, SAMUEL)['id']}", headers=login_headers(client, DANIEL),
                      json={"phone": "+254700999888"}).status_code == 403


def test_admin_deactivates_patient_and_future_appointments_cancelled(app, client):
    me = profile(app, GRACE)
    response = client.delete(f"/api/patients/{me['id']}", headers=login_headers(client, ADMIN))
    assert response.status_code == 200
    assert response.get_json()["data"]["cancelled_appointments"] >= 1
    assert client.post("/api/auth/login", json={"email": GRACE, "password": "TestPass123"}).status_code == 403


def test_missing_patient_404_for_admin(client):
    assert client.get("/api/patients/pat_nope", headers=login_headers(client, ADMIN)).status_code == 404
    assert client.patch("/api/patients/pat_nope/status", json={"is_active": False},
                        headers=login_headers(client, ADMIN)).status_code == 404


def test_dashboard_stats_are_role_specific(client):
    admin = client.get("/api/dashboard/stats", headers=login_headers(client, ADMIN)).get_json()["data"]
    assert admin["active_doctors"] == 6 and admin["active_patients"] == 6
    doctor = client.get("/api/dashboard/stats", headers=login_headers(client, AMINA)).get_json()["data"]
    assert doctor["role"] == "doctor" and "active_doctors" not in doctor
    patient = client.get("/api/dashboard/stats", headers=login_headers(client, LAYLA)).get_json()["data"]
    assert patient["role"] == "patient" and "active_patients" not in patient
    assert client.get("/api/dashboard/stats").status_code == 401
