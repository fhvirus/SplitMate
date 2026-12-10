"""Groups and membership (backend: routers/groups.py, deps.require_member)."""

import pytest


def audit_actions(db, group_id):
    return [r["action"] for r in db.execute(
        "SELECT action FROM audit_logs WHERE group_id = %s ORDER BY log_id", (group_id,)).fetchall()]


def test_create_group_makes_creator_a_member_and_logs_it(client, db, make_user, make_group):
    u = make_user()
    gid = make_group(u, base_currency="JPY", settlement_mode="simplified")["group_id"]
    g = client.get(f"/api/groups/{gid}", headers=u["headers"]).json()
    assert (g["member_count"], g["base_currency"], g["settlement_mode"]) == (1, "JPY", "simplified")
    assert audit_actions(db, gid) == ["create"]


@pytest.mark.parametrize("code", ["XXX", "ABCD"])  # ABCD is too long for CHAR(3): was a 500
def test_create_group_unknown_currency(client, make_user, code):
    u = make_user()
    r = client.post("/api/groups", headers=u["headers"], json={"group_name": "G", "base_currency": code})
    assert r.status_code == 422 and "Unknown or inactive currency" in r.json()["detail"]


def test_create_group_inactive_currency(client, db, make_user):
    u = make_user()
    db.execute("UPDATE currencies SET is_active = FALSE WHERE code = 'THB'")
    try:
        r = client.post("/api/groups", headers=u["headers"], json={"group_name": "G", "base_currency": "THB"})
    finally:
        db.execute("UPDATE currencies SET is_active = TRUE WHERE code = 'THB'")
    assert r.status_code == 422 and "inactive currency" in r.json()["detail"]


def test_non_member_cannot_see_group(client, make_user, make_group):
    owner, other = make_user(), make_user()
    gid = make_group(owner)["group_id"]
    assert client.get(f"/api/groups/{gid}", headers=other["headers"]).status_code == 404
    assert client.get(f"/api/groups/{gid}/members", headers=other["headers"]).status_code == 404


def test_join_by_id_without_approval(client, db, make_user, make_group):
    owner, joiner = make_user(), make_user()
    gid = make_group(owner)["group_id"]
    assert client.post(f"/api/groups/{gid}/members/me", headers=joiner["headers"]).status_code == 204
    assert client.get(f"/api/groups/{gid}", headers=joiner["headers"]).json()["member_count"] == 2
    assert gid in [g["group_id"] for g in client.get("/api/groups", headers=joiner["headers"]).json()]
    assert audit_actions(db, gid) == ["create", "join"]


def test_join_twice_changes_nothing(client, db, make_user, make_group):
    owner = make_user()
    gid = make_group(owner)["group_id"]
    assert client.post(f"/api/groups/{gid}/members/me", headers=owner["headers"]).status_code == 204
    assert audit_actions(db, gid) == ["create"]


def test_join_unknown_group(client, make_user):
    u = make_user()
    r = client.post("/api/groups/00000000-0000-0000-0000-000000000000/members/me", headers=u["headers"])
    assert r.status_code == 404


def test_leave_keeps_membership_row_and_history(client, db, make_user, make_group):
    owner, member = make_user(), make_user()
    gid = make_group(owner)["group_id"]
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
    gid = make_group(owner)["group_id"]
    assert client.delete(f"/api/groups/{gid}/members/me", headers=other["headers"]).status_code == 404


def test_rejoin_after_leaving(client, db, make_user, make_group):
    owner, member = make_user(), make_user()
    gid = make_group(owner)["group_id"]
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


def test_leave_needs_no_open_debts_in_original_mode(client, trio):
    """Alice owes bob 100 and carol owes alice 100: alice's net is 0, but if she
    left, carol could never repay her (R3). So she can't leave yet."""
    t = trio()
    _expense(client, t, 200, payer="b", splitters="ab")
    _expense(client, t, 200, payer="a", splitters="ac")
    r = _leave(client, t, "a")
    assert r.status_code == 422 and "unpaid debts" in r.json()["detail"], r.text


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


def test_switch_to_simplified_once(client, db, trio):
    """R4 one way; the switch is logged once; old debts stay (D2); new expenses make no debts."""
    t = trio()
    _expense(client, t, 200, splitters="ab")                       # bob owes alice 100
    url = f"/api/groups/{t['group']}/settlement-mode"
    r = client.patch(url, headers=t["b"]["headers"])
    assert r.status_code == 200 and r.json()["settlement_mode"] == "simplified" and r.json()["mode_switched_at"]
    assert client.patch(url, headers=t["a"]["headers"]).json()["mode_switched_at"] == r.json()["mode_switched_at"]
    assert audit_actions(db, t["group"]).count("switch") == 1
    assert _expense(client, t, 90)["debts"] == []
    bal = client.get(f"/api/groups/{t['group']}/balances", headers=t["a"]["headers"]).json()["balances"]
    assert {(b["user_id"], b["balance"]) for b in bal} == {
        (t["a"]["user_id"], "160.00"), (t["b"]["user_id"], "-130.00"), (t["c"]["user_id"], "-30.00")}


def test_history_newest_first_with_names(client, trio, make_user):
    t = trio()
    e = _expense(client, t, 300)
    client.delete(f"/api/expenses/{e['expense_id']}", headers=t["b"]["headers"])
    rows = client.get(f"/api/groups/{t['group']}/history", headers=t["c"]["headers"]).json()
    assert [(r["entity_type"], r["action"]) for r in rows] == [
        ("expense", "delete"), ("expense", "create"), ("member", "join"), ("member", "join"), ("group", "create")]
    assert rows[0]["actor_id"] == t["b"]["user_id"] and rows[0]["actor_name"] == "bob"
    assert rows[0]["entity_id"] == str(e["expense_id"])
    assert len(client.get(f"/api/groups/{t['group']}/history?limit=2&offset=1", headers=t["a"]["headers"]).json()) == 2
    assert client.get(f"/api/groups/{t['group']}/history", headers=make_user()["headers"]).status_code == 404
    assert client.patch(f"/api/groups/{t['group']}/settlement-mode", headers=make_user()["headers"]).status_code == 404


def test_health(client):
    assert client.get("/api/health").json()["postgres"] == "ok"


def test_reference_data(client):
    codes = [c["code"] for c in client.get("/api/currencies").json()]
    assert {"TWD", "USD", "JPY"} <= set(codes)
    assert len(client.get("/api/categories").json()) > 0


def test_list_shows_only_my_groups(client, register, make_group):
    alice, bob = register("alice"), register("bob")
    make_group(alice, group_name="Alice's")
    make_group(bob, group_name="Bob's")
    names = [g["group_name"] for g in client.get("/api/groups", headers=alice.headers).json()]
    assert names == ["Alice's"]


def test_members_list(client, register, make_group, add_member):
    alice, bob = register("alice"), register("bob")
    g = make_group(alice)
    add_member(g, bob)
    members = client.get(f"/api/groups/{g['group_id']}/members", headers=bob.headers).json()
    assert {m["user_name"] for m in members} == {"alice", "bob"}
    assert client.get(f"/api/groups/{g['group_id']}", headers=alice.headers).json()["member_count"] == 2


def test_bad_group_id_is_422(client, register):
    alice = register("alice")
    assert client.get("/api/groups/not-a-uuid", headers=alice.headers).status_code == 422
