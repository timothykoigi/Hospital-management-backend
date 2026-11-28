from werkzeug.security import check_password_hash

from tests.helpers import ADMIN, AMINA, GRACE, PASSWORD, login_headers

NEW_PATIENT = {
    "full_name": "Test Person",
    "email": "Test.Person@Example.org",
    "password": "Str0ngPassw0rd",
    "date_of_birth": "1990-05-01",
}


def test_register_creates_patient_and_returns_token(client):
    response = client.post("/api/auth/register", json=NEW_PATIENT)
    assert response.status_code == 201
    data = response.get_json()["data"]
    assert data["user"]["role"] == "patient"
    assert data["user"]["email"] == "test.person@example.org"  # normalised
    assert data["profile"]["full_name"] == "Test Person"
    assert "password_hash" not in response.get_data(as_text=True)


def test_register_cannot_choose_role(client):
    response = client.post("/api/auth/register", json={**NEW_PATIENT, "role": "admin", "is_active": False})
    assert response.get_json()["data"]["user"]["role"] == "patient"


def test_register_duplicate_email_conflict(client):
    client.post("/api/auth/register", json=NEW_PATIENT)
    response = client.post("/api/auth/register", json=NEW_PATIENT)
    assert response.status_code == 409
    assert response.get_json()["error"]["code"] == "email_taken"


def test_register_validation_errors(client):
    response = client.post("/api/auth/register", json={"email": "nope", "password": "short"})
    assert response.status_code == 422
    details = response.get_json()["error"]["details"]
    assert {"full_name", "email", "password", "date_of_birth"} <= set(details)


def test_passwords_are_hashed_in_storage(store):
    for user in store.read("users"):
        assert user["password_hash"] != PASSWORD
        assert PASSWORD not in user["password_hash"]
        assert check_password_hash(user["password_hash"], PASSWORD)
        assert not check_password_hash(user["password_hash"], "wrong-password")


def test_login_success_and_no_hash_leak(client):
    response = client.post("/api/auth/login", json={"email": GRACE.upper(), "password": PASSWORD})
    assert response.status_code == 200
    assert "password_hash" not in response.get_data(as_text=True)
    assert response.get_json()["data"]["token_type"] == "Bearer"


def test_login_failures_use_same_message(client):
    wrong = client.post("/api/auth/login", json={"email": GRACE, "password": "bad"})
    unknown = client.post("/api/auth/login", json={"email": "ghost@example.org", "password": "bad"})
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.get_json()["error"]["message"] == unknown.get_json()["error"]["message"]


def test_login_requires_fields(client):
    assert client.post("/api/auth/login", json={}).status_code == 422


def test_deactivated_account_cannot_login(client, store):
    user = next(u for u in store.read("users") if u["email"] == GRACE)
    store.update("users", user["id"], {"is_active": False})
    response = client.post("/api/auth/login", json={"email": GRACE, "password": PASSWORD})
    assert response.status_code == 403
    assert response.get_json()["error"]["code"] == "account_disabled"


def test_me_requires_token(client):
    assert client.get("/api/auth/me").status_code == 401
    assert client.get("/api/auth/me", headers={"Authorization": "Bearer fake"}).status_code == 401


def test_me_returns_profile(client):
    response = client.get("/api/auth/me", headers=login_headers(client, AMINA))
    body = response.get_json()["data"]
    assert body["user"]["role"] == "doctor"
    assert body["profile"]["speciality"] == "Cardiology"


def test_logout_revokes_token(client):
    headers = login_headers(client, GRACE)
    assert client.post("/api/auth/logout", headers=headers).status_code == 200
    assert client.get("/api/auth/me", headers=headers).status_code == 401


def test_change_password(client):
    headers = login_headers(client, GRACE)
    bad = client.post("/api/auth/change-password", headers=headers,
                      json={"current_password": "wrong", "new_password": "NewPassw0rd1"})
    assert bad.status_code == 422
    other_session = login_headers(client, GRACE)
    ok = client.post("/api/auth/change-password", headers=headers,
                     json={"current_password": PASSWORD, "new_password": "NewPassw0rd1"})
    assert ok.status_code == 200
    assert client.get("/api/auth/me", headers=other_session).status_code == 401  # other devices logged out
    assert client.post("/api/auth/login", json={"email": GRACE, "password": "NewPassw0rd1"}).status_code == 200


def test_role_based_access_control(client):
    patient, doctor, admin = (login_headers(client, e) for e in (GRACE, AMINA, ADMIN))
    for url in ("/api/admin/users", "/api/admin/reports", "/api/admin/activity-log"):
        assert client.get(url, headers=patient).status_code == 403
        assert client.get(url, headers=doctor).status_code == 403
        assert client.get(url, headers=admin).status_code == 200


def test_login_rate_limit(app):
    app.config.update(RATELIMIT_ENABLED=True, RATE_LIMITS={"login": (3, 60), "register": (5, 60)})
    client = app.test_client()
    codes = [client.post("/api/auth/login", json={"email": GRACE, "password": "bad"}).status_code for _ in range(5)]
    assert codes[:3] == [401, 401, 401]
    assert codes[3] == 429
    limited = client.post("/api/auth/login", json={"email": GRACE, "password": "bad"})
    assert "Retry-After" in limited.headers


def test_session_expiry(client, store):
    headers = login_headers(client, GRACE)
    store.replace_all("sessions", [{**s, "expires_at": "2000-01-01T00:00:00+00:00"} for s in store.read("sessions")])
    assert client.get("/api/auth/me", headers=headers).status_code == 401
