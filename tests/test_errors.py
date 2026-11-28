from tests.helpers import ADMIN, GRACE, login_headers


def test_health_check(client):
    response = client.get("/api/health")
    assert response.status_code == 200 and response.get_json()["data"]["status"] == "ok"


def test_unknown_route_returns_json_404(client):
    response = client.get("/api/does-not-exist")
    assert response.status_code == 404
    body = response.get_json()
    assert body["success"] is False and body["error"]["code"] == "not_found"


def test_wrong_method_returns_json_405(client):
    response = client.delete("/api/health")
    assert response.status_code == 405 and response.get_json()["success"] is False


def test_invalid_json_body(client):
    response = client.post("/api/auth/login", data="not json", content_type="application/json")
    assert response.status_code == 400
    assert response.get_json()["error"]["code"] == "invalid_json"
    assert client.post("/api/auth/login", json=["a", "list"]).status_code == 400


def test_payload_too_large(app, client):
    app.config["MAX_CONTENT_LENGTH"] = 100
    response = client.post("/api/auth/login", json={"email": "a" * 500, "password": "x"})
    assert response.status_code == 413


def test_error_format_is_consistent(client):
    for response in (
        client.get("/api/auth/me"),
        client.post("/api/auth/login", json={}),
        client.get("/api/nothing"),
        client.get("/api/doctors/doc_x", headers=login_headers(client, GRACE)),
        client.get("/api/admin/users", headers=login_headers(client, GRACE)),
    ):
        body = response.get_json()
        assert body["success"] is False
        assert set(body["error"]) >= {"code", "message"}


def test_security_headers(client):
    headers = client.get("/api/health").headers
    assert headers["X-Content-Type-Options"] == "nosniff"
    assert headers["Cache-Control"] == "no-store"


def test_cors_allows_only_configured_origins(client):
    allowed = client.get("/api/health", headers={"Origin": "http://localhost:5173"})
    assert allowed.headers.get("Access-Control-Allow-Origin") == "http://localhost:5173"
    blocked = client.get("/api/health", headers={"Origin": "http://evil.example"})
    assert "Access-Control-Allow-Origin" not in blocked.headers


def test_departments_and_specialities(client):
    admin, patient = login_headers(client, ADMIN), login_headers(client, GRACE)
    assert len(client.get("/api/departments", headers=patient).get_json()["data"]) == 6
    assert any(s["name"] == "Sports Medicine" for s in client.get("/api/specialities", headers=patient).get_json()["data"])
    assert client.post("/api/departments", headers=patient, json={"name": "X", "specialities": ["Y"]}).status_code == 403
    created = client.post("/api/departments", headers=admin, json={"name": "Oncology", "specialities": ["Oncology"]})
    assert created.status_code == 201
    assert client.post("/api/departments", headers=admin, json={"name": "oncology", "specialities": ["A"]}).status_code == 409
    dept_id = created.get_json()["data"]["id"]
    assert client.put(f"/api/departments/{dept_id}", headers=admin, json={"description": "Cancer care"}).status_code == 200
    assert client.delete(f"/api/departments/{dept_id}", headers=admin).status_code == 200
    cardiology = next(d for d in client.get("/api/departments", headers=admin).get_json()["data"] if d["name"] == "Cardiology")
    assert client.delete(f"/api/departments/{cardiology['id']}", headers=admin).status_code == 409
    assert client.post("/api/departments", headers=admin, json={"name": "Empty", "specialities": []}).status_code == 422


def test_admin_user_management_and_reports(client):
    admin = login_headers(client, ADMIN)
    created = client.post("/api/admin/users", headers=admin,
                          json={"full_name": "Second Admin", "email": "admin2@hms-demo.example", "password": "Str0ngPassw0rd"})
    assert created.status_code == 201 and created.get_json()["data"]["role"] == "admin"
    me = next(u for u in client.get("/api/admin/users?role=admin", headers=admin).get_json()["data"] if u["email"] == ADMIN)
    assert client.patch(f"/api/admin/users/{me['id']}/status", json={"is_active": False}, headers=admin).status_code == 403
    new_id = created.get_json()["data"]["id"]
    assert client.patch(f"/api/admin/users/{new_id}/status", json={"is_active": False}, headers=admin).status_code == 200
    reports = client.get("/api/admin/reports", headers=admin).get_json()["data"]
    assert len(reports["monthly_activity"]) == 6 and reports["appointments_by_status"]["completed"] == 4
