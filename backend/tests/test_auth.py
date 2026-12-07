"""Accounts: register, login, current user, change password, suspended users."""


def test_register_returns_token_and_lowercases_email(client):
    r = client.post("/api/auth/register", json={"user_name": "Alice", "email": "Alice@Test.com", "password": "password123"})
    assert r.status_code == 201
    body = r.json()
    assert body["access_token"]
    assert body["user"]["email"] == "alice@test.com"
    assert body["user"]["role"] == "user"


def test_duplicate_email_is_409(client, register):
    register("alice")
    r = client.post("/api/auth/register", json={"user_name": "x", "email": "ALICE@test.com", "password": "password123"})
    assert r.status_code == 409


def test_short_password_is_rejected(client):
    r = client.post("/api/auth/register", json={"user_name": "a", "email": "a@test.com", "password": "short"})
    assert r.status_code == 422


def test_login_and_me(client, register):
    alice = register("alice")
    r = client.post("/api/auth/login", json={"email": alice.email, "password": "password123"})
    assert r.status_code == 200
    token = r.json()["access_token"]
    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"}).json()
    assert me["user_id"] == alice.id


def test_wrong_password_is_401(client, register):
    alice = register("alice")
    r = client.post("/api/auth/login", json={"email": alice.email, "password": "wrong-password"})
    assert r.status_code == 401


def test_no_or_bad_token_is_401(client):
    assert client.get("/api/auth/me").status_code == 401
    assert client.get("/api/auth/me", headers={"Authorization": "Bearer nonsense"}).status_code == 401


def test_change_password(client, register):
    alice = register("alice")
    r = client.put("/api/auth/password", headers=alice.headers,
                   json={"old_password": "password123", "new_password": "newpassword456"})
    assert r.status_code == 204
    assert client.post("/api/auth/login", json={"email": alice.email, "password": "password123"}).status_code == 401
    assert client.post("/api/auth/login", json={"email": alice.email, "password": "newpassword456"}).status_code == 200


def test_change_password_needs_old_password(client, register):
    alice = register("alice")
    r = client.put("/api/auth/password", headers=alice.headers,
                   json={"old_password": "wrong", "new_password": "newpassword456"})
    assert r.status_code == 400


def test_suspended_user_is_locked_out(client, register, db):
    alice = register("alice")
    db.execute("UPDATE users SET status = 'suspended' WHERE user_id = %s", (alice.id,))
    # existing token stops working, and login is refused
    assert client.get("/api/auth/me", headers=alice.headers).status_code == 401
    assert client.post("/api/auth/login", json={"email": alice.email, "password": "password123"}).status_code == 403


def test_operator_routes_need_operator_role(client, register):
    user = register("alice")
    op = register("olivia", role="operator")
    assert client.get("/api/admin/users", headers=user.headers).status_code == 403
    assert client.get("/api/admin/users", headers=op.headers).status_code != 403
