from tests.helpers import ADMIN, AMINA, DANIEL, GRACE, PASSWORD, login_headers, profile


def new_doctor_payload(app):
    cardiology = next(d for d in app.extensions["store"].read("departments") if d["name"] == "Cardiology")
    return {
        "full_name": "Dr. New Doctor", "email": "new.doctor@hms-demo.example", "password": "Str0ngPassw0rd",
        "department_id": cardiology["id"], "speciality": "Cardiology", "years_experience": 3,
        "available_days": [0, 1], "work_start": "09:00", "work_end": "12:00",
    }


def test_admin_creates_doctor(app, client):
    response = client.post("/api/doctors", json=new_doctor_payload(app), headers=login_headers(client, ADMIN))
    assert response.status_code == 201
    assert "password" not in response.get_data(as_text=True)
    assert login_headers(client, "new.doctor@hms-demo.example", "Str0ngPassw0rd")
    log = client.get("/api/admin/activity-log", headers=login_headers(client, ADMIN)).get_json()["data"]
    assert log[0]["action"] == "doctor.create"


def test_only_admin_can_create_doctor(app, client):
    payload = new_doctor_payload(app)
    for email in (GRACE, AMINA):
        assert client.post("/api/doctors", json=payload, headers=login_headers(client, email)).status_code == 403
    assert client.post("/api/doctors", json=payload).status_code == 401


def test_create_doctor_validation(app, client):
    admin = login_headers(client, ADMIN)
    payload = new_doctor_payload(app)
    bad = client.post("/api/doctors", headers=admin, json={**payload, "speciality": "Astrology", "work_end": "09:10"})
    assert bad.status_code == 422
    assert {"speciality", "work_end"} <= set(bad.get_json()["error"]["details"])
    dup = client.post("/api/doctors", headers=admin, json={**payload, "email": AMINA})
    assert dup.status_code == 409


def test_list_search_and_pagination(client):
    patient = login_headers(client, GRACE)
    body = client.get("/api/doctors?per_page=2&page=2", headers=patient).get_json()
    assert body["meta"] == {"page": 2, "per_page": 2, "total": 6, "total_pages": 3}
    assert len(body["data"]) == 2
    found = client.get("/api/doctors?q=dermat", headers=patient).get_json()["data"]
    assert [d["full_name"] for d in found] == ["Dr. Priya Raman"]
    assert client.get("/api/doctors?per_page=0", headers=patient).status_code == 422


def test_patients_see_public_doctor_fields_only(client):
    data = client.get("/api/doctors", headers=login_headers(client, GRACE)).get_json()["data"][0]
    assert "email" not in data and "phone" not in data
    admin_view = client.get("/api/doctors", headers=login_headers(client, ADMIN)).get_json()["data"][0]
    assert "email" in admin_view


def test_missing_doctor_404(client):
    assert client.get("/api/doctors/doc_missing", headers=login_headers(client, GRACE)).status_code == 404


def test_doctor_edits_only_own_safe_fields(app, client):
    amina, daniel = login_headers(client, AMINA), login_headers(client, DANIEL)
    me, other = profile(app, AMINA), profile(app, DANIEL)
    assert client.put(f"/api/doctors/{me['id']}", json={"phone": "+254700123456"}, headers=amina).status_code == 200
    assert client.put(f"/api/doctors/{other['id']}", json={"phone": "+254700123456"}, headers=amina).status_code == 403
    assert client.put(f"/api/doctors/{me['id']}", json={"consultation_fee": 1}, headers=amina).status_code == 403
    assert client.put(f"/api/doctors/{me['id']}", json={"phone": "x"}, headers=daniel).status_code == 403


def test_admin_updates_doctor(app, client):
    me = profile(app, AMINA)
    response = client.put(f"/api/doctors/{me['id']}", json={"years_experience": 20, "work_end": "17:00"},
                          headers=login_headers(client, ADMIN))
    assert response.status_code == 200
    assert response.get_json()["data"]["years_experience"] == 20


def test_deactivating_doctor_cancels_future_appointments_and_blocks_login(app, client):
    me = profile(app, AMINA)
    admin = login_headers(client, ADMIN)
    response = client.patch(f"/api/doctors/{me['id']}/status", json={"is_active": False}, headers=admin)
    assert response.status_code == 200
    assert response.get_json()["data"]["cancelled_appointments"] >= 1
    assert client.post("/api/auth/login", json={"email": AMINA, "password": PASSWORD}).status_code == 403
    listed = client.get("/api/doctors", headers=login_headers(client, GRACE)).get_json()["data"]
    assert me["id"] not in [d["id"] for d in listed]
    assert client.get(f"/api/doctors/{me['id']}", headers=login_headers(client, GRACE)).status_code == 404
    assert client.patch(f"/api/doctors/{me['id']}/status", json={"is_active": "no"}, headers=admin).status_code == 422


def test_delete_is_a_soft_delete(app, client):
    me = profile(app, DANIEL)
    response = client.delete(f"/api/doctors/{me['id']}", headers=login_headers(client, ADMIN))
    assert response.status_code == 200
    assert app.extensions["store"].get("doctors", me["id"])["is_active"] is False


def test_availability_endpoint(app, client):
    from tests.helpers import next_workday
    me = profile(app, AMINA)
    day = next_workday(me)
    data = client.get(f"/api/doctors/{me['id']}/availability?date={day}",
                      headers=login_headers(client, GRACE)).get_json()["data"]
    assert data["works_this_day"] and data["slots"][0]["time"] == "08:00"
    assert client.get(f"/api/doctors/{me['id']}/availability?date=bad", headers=login_headers(client, GRACE)).status_code == 422
