from tests.conftest import PASSWORD


def test_login_returns_token_and_user(client, data):
    r = client.post("/api/auth/login", json={"email": "STAFF@fm.example.com", "password": PASSWORD})
    assert r.status_code == 200
    body = r.json()
    assert body["token_type"] == "bearer"
    assert body["user"]["role"] == "STAFF"


def test_login_rejects_wrong_password(client, data):
    r = client.post("/api/auth/login", json={"email": "staff@fm.example.com", "password": "nope"})
    assert r.status_code == 401


def test_me_requires_token(client, data):
    assert client.get("/api/auth/me").status_code == 401


def test_me_returns_hospital_for_portal_user(client, auth):
    r = client.get("/api/auth/me", headers=auth("alpha"))
    assert r.status_code == 200
    assert r.json()["hospital"]["name"] == "Alpha Hospital"


def test_hospital_user_cannot_manage_products(client, auth, data):
    r = client.post(
        "/api/products/1/adjust-stock", json={"delta": 5, "reason": "count"}, headers=auth("alpha")
    )
    assert r.status_code == 403
