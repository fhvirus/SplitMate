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


def _expense(client, t, amount, payer="a", splitters="abc", currency="TWD"):
    r = client.post(f"/api/groups/{t['group']}/expenses", headers=t[payer]["headers"], json={
        "title": "E", "expense_date": "2026-12-01", "currency": currency, "amount": str(amount),
        "split_method": "equal", "payers": [{"user_id": t[payer]["user_id"], "paid_amount": str(amount)}],
        "splits": [{"user_id": t[k]["user_id"]} for k in splitters]})
    assert r.status_code == 201, r.text
    return r.json()


def _leave(client, t, who):
    return client.delete(f"/api/groups/{t['group']}/members/me", headers=t[who]["headers"])


def test_leave_needs_a_zero_balance_original_mode(client, trio):
    """R11: bob owes alice 100, so neither can leave; carol (not in it) can. A
    3.12 USD repayment settles bob's TWD debt, and then both can leave (D2: M1)."""
    t = trio()
    debt = next(d for d in _expense(client, t, 200, splitters="ab")["debts"])
    for who in ("b", "a"):
        r = _leave(client, t, who)
        assert r.status_code == 422 and "unsettled balance (TWD" in r.json()["detail"], r.text
    assert _leave(client, t, "c").status_code == 204
    r = client.post(f"/api/groups/{t['group']}/repayments", headers=t["b"]["headers"], json={
        "payer_id": t["b"]["user_id"], "payee_id": t["a"]["user_id"], "currency": "USD", "amount": "3.12",
        "repayment_date": "2026-12-02",
        "allocations": [{"debt_id": debt["debt_id"], "paid_amount": "3.12", "applied_amount": "100"}]})
    assert r.status_code == 201, r.text
    assert _leave(client, t, "b").status_code == 204
    assert _leave(client, t, "a").status_code == 204


def test_leave_needs_a_zero_balance_simplified_mode(client, trio):
    t = trio("simplified")
    _expense(client, t, 300)                          # alice +200, bob -100, carol -100
    assert _leave(client, t, "b").status_code == 422
    r = client.post(f"/api/groups/{t['group']}/repayments", headers=t["b"]["headers"], json={
        "payer_id": t["b"]["user_id"], "payee_id": t["a"]["user_id"], "currency": "TWD", "amount": "100",
        "repayment_date": "2026-12-02"})
    assert r.status_code == 201, r.text
    assert _leave(client, t, "b").status_code == 204
    assert _leave(client, t, "a").status_code == 422  # carol still owes her
