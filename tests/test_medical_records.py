from datetime import date, timedelta

from tests.helpers import ADMIN, AMINA, DANIEL, GRACE, LAYLA, SAMUEL, login_headers, profile


def record_payload(app, **overrides):
    data = {
        "patient_id": profile(app, GRACE)["id"],
        "visit_date": date.today().isoformat(),
        "symptoms": "Occasional palpitations",
        "diagnosis": "Benign ectopic beats",
        "treatment_notes": "Reduce caffeine.",
    }
    data.update(overrides)
    return data


def rx_payload(app, **overrides):
    data = {
        "patient_id": profile(app, GRACE)["id"], "medication_name": "Aspirin", "dosage": "75 mg",
        "frequency": "Once daily", "duration": "30 days", "instructions": "After food.",
    }
    data.update(overrides)
    return data


# ---------------------------------------------------------------- medical records
def test_doctor_creates_record_for_authorised_patient(app, client):
    response = client.post("/api/medical-records", json=record_payload(app), headers=login_headers(client, AMINA))
    assert response.status_code == 201
    data = response.get_json()["data"]
    assert data["doctor_name"] == "Dr. Amina Njoroge" and data["patient_name"] == "Grace Wanjiru"
    assert {"created_at", "updated_at", "symptoms", "diagnosis", "treatment_notes", "visit_date"} <= set(data)


def test_doctor_cannot_create_record_for_unrelated_patient(app, client):
    payload = record_payload(app, patient_id=profile(app, SAMUEL)["id"])
    assert client.post("/api/medical-records", json=payload, headers=login_headers(client, AMINA)).status_code == 403


def test_pending_or_cancelled_appointment_is_not_enough_for_clinical_access(app, client):
    # Chloe only has a pending + a cancelled appointment with Dr. Otieno -> no clinical access yet
    kevin = login_headers(client, "kevin.otieno@hms-demo.example")
    chloe = profile(app, "chloe.martin@patients.example")
    assert client.post("/api/medical-records", json=record_payload(app, patient_id=chloe["id"]), headers=kevin).status_code == 403
    assert client.post("/api/prescriptions", json=rx_payload(app, patient_id=chloe["id"]), headers=kevin).status_code == 403
    # ...but he may see her basic profile because the appointment is pending
    assert client.get(f"/api/patients/{chloe['id']}", headers=kevin).status_code == 200


def test_patient_and_admin_cannot_create_records(app, client):
    for email in (GRACE, ADMIN):
        assert client.post("/api/medical-records", json=record_payload(app),
                           headers=login_headers(client, email)).status_code == 403


def test_record_validation(app, client):
    amina = login_headers(client, AMINA)
    bad = client.post("/api/medical-records", json={"patient_id": profile(app, GRACE)["id"]}, headers=amina)
    assert bad.status_code == 422
    assert {"symptoms", "diagnosis"} <= set(bad.get_json()["error"]["details"])
    future = (date.today() + timedelta(days=3)).isoformat()
    assert client.post("/api/medical-records", json=record_payload(app, visit_date=future), headers=amina).status_code == 422
    assert client.post("/api/medical-records", json=record_payload(app, patient_id="pat_none"), headers=amina).status_code == 404
    assert client.post("/api/medical-records", json=record_payload(app, appointment_id="apt_none"), headers=amina).status_code == 422


def test_patient_sees_only_own_records(app, client, store):
    mine = client.get("/api/medical-records", headers=login_headers(client, GRACE)).get_json()["data"]
    assert len(mine) == 1 and mine[0]["patient_id"] == profile(app, GRACE)["id"]
    samuel_record = next(r for r in store.read("medical_records") if r["patient_id"] == profile(app, SAMUEL)["id"])
    assert client.get(f"/api/medical-records/{samuel_record['id']}", headers=login_headers(client, GRACE)).status_code == 403
    assert client.get(f"/api/medical-records/{samuel_record['id']}", headers=login_headers(client, SAMUEL)).status_code == 200


def test_admin_cannot_read_clinical_data(app, client, store):
    admin = login_headers(client, ADMIN)
    assert client.get("/api/medical-records", headers=admin).status_code == 403
    assert client.get("/api/prescriptions", headers=admin).status_code == 403
    rid = store.read("medical_records")[0]["id"]
    assert client.get(f"/api/medical-records/{rid}", headers=admin).status_code == 403


def test_doctor_scope_for_records(app, client, store):
    grace_record = next(r for r in store.read("medical_records") if r["patient_id"] == profile(app, GRACE)["id"])
    assert client.get(f"/api/medical-records/{grace_record['id']}", headers=login_headers(client, AMINA)).status_code == 200
    assert client.get(f"/api/medical-records/{grace_record['id']}", headers=login_headers(client, DANIEL)).status_code == 403
    amina_list = client.get("/api/medical-records", headers=login_headers(client, AMINA)).get_json()["data"]
    assert all(r["patient_id"] == profile(app, GRACE)["id"] for r in amina_list)
    assert client.get("/api/medical-records/rec_missing", headers=login_headers(client, AMINA)).status_code == 404


def test_only_author_can_update_record(app, client, store):
    grace_record = next(r for r in store.read("medical_records") if r["patient_id"] == profile(app, GRACE)["id"])
    url = f"/api/medical-records/{grace_record['id']}"
    ok = client.put(url, json={"diagnosis": "Updated diagnosis"}, headers=login_headers(client, AMINA))
    assert ok.status_code == 200 and ok.get_json()["data"]["diagnosis"] == "Updated diagnosis"
    assert client.put(url, json={"diagnosis": "Hacked"}, headers=login_headers(client, DANIEL)).status_code == 403
    assert client.put(url, json={"diagnosis": "Hacked"}, headers=login_headers(client, GRACE)).status_code == 403
    assert client.put(url, json={"diagnosis": ""}, headers=login_headers(client, AMINA)).status_code == 422


def test_record_search(client):
    found = client.get("/api/medical-records?q=hypertension", headers=login_headers(client, AMINA)).get_json()["data"]
    assert len(found) == 1
    assert client.get("/api/medical-records?q=nothing-matches", headers=login_headers(client, AMINA)).get_json()["data"] == []


# ---------------------------------------------------------------- prescriptions
def test_doctor_creates_prescription(app, client):
    response = client.post("/api/prescriptions", json=rx_payload(app), headers=login_headers(client, AMINA))
    assert response.status_code == 201
    assert response.get_json()["data"]["medication_name"] == "Aspirin"


def test_prescription_permissions(app, client, store):
    assert client.post("/api/prescriptions", json=rx_payload(app), headers=login_headers(client, DANIEL)).status_code == 403
    assert client.post("/api/prescriptions", json=rx_payload(app), headers=login_headers(client, GRACE)).status_code == 403
    assert client.post("/api/prescriptions", json=rx_payload(app), headers=login_headers(client, ADMIN)).status_code == 403
    bad = client.post("/api/prescriptions", json={"patient_id": profile(app, GRACE)["id"]}, headers=login_headers(client, AMINA))
    assert bad.status_code == 422
    assert {"medication_name", "dosage", "frequency", "duration"} <= set(bad.get_json()["error"]["details"])


def test_patient_prescription_visibility(app, client, store):
    mine = client.get("/api/prescriptions", headers=login_headers(client, GRACE)).get_json()["data"]
    assert len(mine) == 1
    other = next(p for p in store.read("prescriptions") if p["patient_id"] == profile(app, SAMUEL)["id"])
    assert client.get(f"/api/prescriptions/{other['id']}", headers=login_headers(client, GRACE)).status_code == 403
    assert client.get(f"/api/prescriptions/{other['id']}", headers=login_headers(client, DANIEL)).status_code == 200
    assert client.get(f"/api/prescriptions/{other['id']}", headers=login_headers(client, AMINA)).status_code == 403
    assert client.get("/api/prescriptions/rx_missing", headers=login_headers(client, GRACE)).status_code == 404
