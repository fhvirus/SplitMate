"""Demo data (backend: app/seed.py, toggled by SEED_DEMO)."""

from app.config import settings
from app.seed import EXTRA_MEMBERS, seed_demo_data


def counts(db):
    return db.execute(
        """
        SELECT (SELECT count(*) FROM users WHERE email LIKE '%%@splitmate.test') AS users,
               (SELECT count(*) FROM groups WHERE group_name = %s)              AS groups,
               (SELECT count(*) FROM group_members m JOIN groups g USING (group_id)
                 WHERE g.group_name = %s AND m.left_at IS NULL)                  AS members
        """,
        (settings.demo_group_name, settings.demo_group_name),
    ).fetchone()


def test_seed_creates_demo_users_and_group_once(client, db):
    seed_demo_data()
    first = counts(db)
    assert first == {"users": 1 + len(EXTRA_MEMBERS), "groups": 1, "members": 1 + len(EXTRA_MEMBERS)}
    seed_demo_data()  # every backend start runs it again
    assert counts(db) == first

    login = client.post("/api/auth/login", json={"email": settings.demo_email, "password": settings.demo_password})
    assert login.status_code == 200
    groups = client.get("/api/groups", headers={"Authorization": f"Bearer {login.json()['access_token']}"}).json()
    assert [g["group_name"] for g in groups] == [settings.demo_group_name]


def test_seed_does_not_re_add_a_member_who_left(client, db):
    seed_demo_data()
    alice = client.post("/api/auth/login", json={"email": "alice@splitmate.test", "password": settings.demo_password})
    headers = {"Authorization": f"Bearer {alice.json()['access_token']}"}
    gid = client.get("/api/groups", headers=headers).json()[0]["group_id"]
    client.delete(f"/api/groups/{gid}/members/me", headers=headers)
    seed_demo_data()
    assert client.get("/api/groups", headers=headers).json() == []
