from app.main import bootstrap_admin  # noqa: F401


def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_login_and_me(client, admin):
    from tests.conftest import _user  # noqa: F401

    r = client.post("/api/auth/login", json={"email": "admin@example.com", "password": "correct-horse-battery"})
    assert r.status_code == 200 and r.json()["role"] == "admin"
    me = client.get("/api/auth/me", headers={"Authorization": "Bearer " + r.json()["access_token"]})
    assert me.json()["email"] == "admin@example.com" and "password_hash" not in me.json()


def test_wrong_password_and_unknown_user_are_401(client, admin):
    assert client.post("/api/auth/login", json={"email": "admin@example.com", "password": "nope"}).status_code == 401
    assert client.post("/api/auth/login", json={"email": "ghost@example.com", "password": "nope"}).status_code == 401


def test_no_or_bad_token_is_401(client):
    assert client.get("/api/companies").status_code == 401
    assert client.get("/api/companies", headers={"Authorization": "Bearer garbage"}).status_code == 401


def test_roles_and_user_management(client, admin, analyst, viewer):
    body = {"email": "new@example.com", "password": "long-enough-password", "role": "viewer"}
    assert client.post("/api/users", json=body, headers=analyst).status_code == 403
    assert client.post("/api/users", json=body, headers=viewer).status_code == 403
    assert client.post("/api/users", json=body, headers=admin).status_code == 201
    assert client.post("/api/users", json=body, headers=admin).status_code == 409
    assert client.post("/api/users", json={**body, "email": "x@example.com", "password": "short"}, headers=admin).status_code == 422
    assert client.post("/api/users", json={**body, "email": "y@example.com", "role": "root"}, headers=admin).status_code == 422
    assert client.get("/api/users", headers=viewer).status_code == 403


def test_viewer_is_read_only(client, viewer):
    assert client.get("/api/companies", headers=viewer).status_code == 200
    assert client.post("/api/ingest/company", json={"lei": "5493" + "0" * 16}, headers=viewer).status_code == 403
    assert client.post("/api/ingest/macro", json={"preset": True}, headers=viewer).status_code == 403
    assert client.post("/api/evaluations", headers=viewer).status_code == 403
