"""Groups and membership (backend: routers/groups.py, deps.require_member)."""


def audit_actions(db, group_id):
    return [r["action"] for r in db.execute(
        "SELECT action FROM audit_logs WHERE group_id = %s ORDER BY log_id", (group_id,)).fetchall()]


def test_create_group_makes_creator_a_member_and_logs_it(client, db, make_user, make_group):
    u = make_user()
    gid = make_group(u, base_currency="JPY", settlement_mode="simplified")
    g = client.get(f"/api/groups/{gid}", headers=u["headers"]).json()
    assert (g["member_count"], g["base_currency"], g["settlement_mode"]) == (1, "JPY", "simplified")
    assert audit_actions(db, gid) == ["create"]


def test_create_group_unknown_currency(client, make_user):
    u = make_user()
    r = client.post("/api/groups", headers=u["headers"], json={"group_name": "G", "base_currency": "XXX"})
    assert r.status_code == 422


def test_non_member_cannot_see_group(client, make_user, make_group):
    owner, other = make_user(), make_user()
    gid = make_group(owner)
    assert client.get(f"/api/groups/{gid}", headers=other["headers"]).status_code == 404
    assert client.get(f"/api/groups/{gid}/members", headers=other["headers"]).status_code == 404


def test_join_by_id_without_approval(client, db, make_user, make_group):
    owner, joiner = make_user(), make_user()
    gid = make_group(owner)
    assert client.post(f"/api/groups/{gid}/members/me", headers=joiner["headers"]).status_code == 204
    assert client.get(f"/api/groups/{gid}", headers=joiner["headers"]).json()["member_count"] == 2
    assert gid in [g["group_id"] for g in client.get("/api/groups", headers=joiner["headers"]).json()]
    assert audit_actions(db, gid) == ["create", "join"]


def test_join_twice_changes_nothing(client, db, make_user, make_group):
    owner = make_user()
    gid = make_group(owner)
    assert client.post(f"/api/groups/{gid}/members/me", headers=owner["headers"]).status_code == 204
    assert audit_actions(db, gid) == ["create"]


def test_join_unknown_group(client, make_user):
    u = make_user()
    r = client.post("/api/groups/00000000-0000-0000-0000-000000000000/members/me", headers=u["headers"])
    assert r.status_code == 404


def test_leave_keeps_membership_row_and_history(client, db, make_user, make_group):
    owner, member = make_user(), make_user()
    gid = make_group(owner)
    client.post(f"/api/groups/{gid}/members/me", headers=member["headers"])
    assert client.delete(f"/api/groups/{gid}/members/me", headers=member["headers"]).status_code == 204

    assert client.get(f"/api/groups/{gid}", headers=member["headers"]).status_code == 404   # can't see it now
    assert gid not in [g["group_id"] for g in client.get("/api/groups", headers=member["headers"]).json()]
    members = client.get(f"/api/groups/{gid}/members", headers=owner["headers"]).json()
    row = next(m for m in members if m["user_id"] == member["user_id"])
    assert row["left_at"] is not None                                                        # still listed as "left"
    assert audit_actions(db, gid) == ["create", "join", "leave"]


def test_leave_when_not_a_member(client, make_user, make_group):
    owner, other = make_user(), make_user()
    gid = make_group(owner)
    assert client.delete(f"/api/groups/{gid}/members/me", headers=other["headers"]).status_code == 404


def test_rejoin_after_leaving(client, db, make_user, make_group):
    owner, member = make_user(), make_user()
    gid = make_group(owner)
    client.post(f"/api/groups/{gid}/members/me", headers=member["headers"])
    client.delete(f"/api/groups/{gid}/members/me", headers=member["headers"])
    assert client.post(f"/api/groups/{gid}/members/me", headers=member["headers"]).status_code == 204
    row = db.execute("SELECT left_at FROM group_members WHERE group_id = %s AND user_id = %s",
                     (gid, member["user_id"])).fetchone()
    assert row["left_at"] is None
    assert audit_actions(db, gid) == ["create", "join", "leave", "join"]
