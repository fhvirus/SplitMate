"""Accounts and roles (backend: routers/auth.py, auth.py, schemas.py)."""


def test_register_returns_token_and_user(client):
    r = client.post("/api/auth/register", json={"user_name": " Ann ", "email": " Ann@Test.example ", "password": "password1"})
    assert r.status_code == 201
    user = r.json()["user"]
    assert user["user_name"] == "Ann" and user["email"] == "ann@test.example"  # trimmed, email lower-cased
    assert user["role"] == "user" and user["status"] == "active"


def test_register_duplicate_email_any_case(client, make_user):
    u = make_user()
    r = client.post("/api/auth/register", json={"user_name": "x", "email": u["email"].upper(), "password": "password1"})
    assert r.status_code == 409
    assert "already registered" in r.json()["detail"]


def test_register_rejects_bad_input(client):
    for body in ({"user_name": "a", "email": "a@b", "password": "password1"},     # no dot in domain
                 {"user_name": "a", "email": "abc", "password": "password1"},
                 {"user_name": "", "email": "x@y.com", "password": "password1"},  # empty name
                 {"user_name": "a", "email": "x@y.com", "password": "short"},     # < 8 chars
                 {"user_name": "a", "email": "x@y.com", "password": "密碼" * 13}): # 78 bytes > bcrypt's 72
        assert client.post("/api/auth/register", json=body).status_code == 422, body


def test_password_limit_is_bytes_not_characters(client):
    ok = client.post("/api/auth/register", json={"user_name": "z", "email": "zh@test.example", "password": "密碼" * 12})
    assert ok.status_code == 201  # 24 Chinese characters = 72 bytes: the most bcrypt reads
    r = client.post("/api/auth/register", json={"user_name": "z", "email": "zh2@test.example", "password": "密碼" * 13})
    assert r.status_code == 422 and "72 bytes" in str(r.json()["detail"])


def test_login(client, make_user):
    u = make_user()
    ok = client.post("/api/auth/login", json={"email": u["email"], "password": u["password"]})
    assert ok.status_code == 200 and ok.json()["user"]["user_id"] == u["user_id"]
    bad = client.post("/api/auth/login", json={"email": u["email"], "password": "wrong-pass"})
    assert bad.status_code == 401
    unknown = client.post("/api/auth/login", json={"email": "nobody@test.example", "password": "x"})
    assert unknown.status_code == 401 and unknown.json()["detail"] == bad.json()["detail"]  # same message: no account probing


def test_requests_need_a_valid_token(client):
    assert client.get("/api/groups").status_code == 401
    assert client.get("/api/groups", headers={"Authorization": "Bearer not-a-token"}).status_code == 401


def test_suspended_user_is_locked_out(client, db, make_user):
    u = make_user()
    db.execute("UPDATE users SET status = 'suspended' WHERE user_id = %s", (u["user_id"],))
    assert client.post("/api/auth/login", json={"email": u["email"], "password": u["password"]}).status_code == 403
    assert client.get("/api/auth/me", headers=u["headers"]).status_code == 401  # old token stops working too


def test_change_password(client, make_user):
    u = make_user()
    wrong = client.put("/api/auth/password", headers=u["headers"], json={"old_password": "nope", "new_password": "newpass99"})
    assert wrong.status_code == 400
    too_long = client.put("/api/auth/password", headers=u["headers"], json={"old_password": u["password"], "new_password": "x" * 73})
    assert too_long.status_code == 422
    ok = client.put("/api/auth/password", headers=u["headers"], json={"old_password": u["password"], "new_password": "newpass99"})
    assert ok.status_code == 204
    assert client.post("/api/auth/login", json={"email": u["email"], "password": "newpass99"}).status_code == 200


def test_operator_routes_need_operator_role(client, db, make_user):
    u = make_user()
    assert client.get("/api/admin/users", headers=u["headers"]).status_code == 403
    db.execute("UPDATE users SET role = 'operator' WHERE user_id = %s", (u["user_id"],))
    assert client.get("/api/admin/users", headers=u["headers"]).status_code != 403  # role checked per request
