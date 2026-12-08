"""Expense endpoints (backend: routers/expenses.py)."""

import pytest


@pytest.fixture
def trio(client, make_user, make_group):
    """alice (owner), bob and carol in one group. trio(mode=...) for another mode."""

    def _make(mode="original"):
        a, b, c = make_user("alice"), make_user("bob"), make_user("carol")
        gid = make_group(a, settlement_mode=mode)
        for u in (b, c):
            assert client.post(f"/api/groups/{gid}/members/me", headers=u["headers"]).status_code == 204
        return {"group": gid, "a": a, "b": b, "c": c}

    return _make


def body(t, amount="300", method="equal", payers=None, splits=None, **extra):
    """An expense paid by alice and shared equally by all three, unless overridden."""
    a, b, c = t["a"]["user_id"], t["b"]["user_id"], t["c"]["user_id"]
    return {"title": "Dinner", "expense_date": "2026-12-01", "currency": "TWD", "amount": amount,
            "split_method": method,
            "payers": payers if payers is not None else [{"user_id": a, "paid_amount": amount}],
            "splits": splits if splits is not None else [{"user_id": a}, {"user_id": b}, {"user_id": c}],
            **extra}


def create(client, t, who="a", **kw):
    return client.post(f"/api/groups/{t['group']}/expenses", headers=t[who]["headers"], json=body(t, **kw))


def repay(db, t, debt):
    """Record a repayment of a whole debt directly in the DB (repayment endpoints come in step 3)."""
    with db.transaction():
        rid = db.execute(
            """INSERT INTO repayments (group_id, payer_id, payee_id, currency, amount, repayment_date, created_by)
               VALUES (%s, %s, %s, 'TWD', %s, CURRENT_DATE, %s) RETURNING repayment_id""",
            (t["group"], debt["debtor_id"], debt["creditor_id"], debt["amount"], debt["debtor_id"]),
        ).fetchone()["repayment_id"]
        db.execute("INSERT INTO repayment_allocations VALUES (%s, %s, %s, %s)",
                   (rid, debt["debt_id"], debt["amount"], debt["amount"]))
    return rid


def audit(db, expense_id):
    return [(r["action"], r["summary"]) for r in db.execute(
        "SELECT action, summary FROM audit_logs WHERE entity_type = 'expense' AND entity_id = %s ORDER BY log_id",
        (str(expense_id),))]


# ── create ──────────────────────────────────────────────────────────────────

def test_create_original_mode_generates_debts(client, db, trio):
    t = trio()
    r = create(client, t, amount="100")
    assert r.status_code == 201, r.text
    e = r.json()
    a, b, c = t["a"]["user_id"], t["b"]["user_id"], t["c"]["user_id"]
    assert e["amount"] == "100.00" and e["version"] == 1 and not e["has_repayments"]       # money as exact strings
    assert [(s["user_id"], s["owed_amount"]) for s in e["splits"]] == sorted(
        [(a, "33.34"), (b, "33.33"), (c, "33.33")])
    assert [(d["creditor_id"], d["debtor_id"], d["amount"], d["status"]) for d in e["debts"]] == [
        (a, b, "33.33", "unpaid"), (a, c, "33.33", "unpaid")]
    assert audit(db, e["expense_id"])[0][0] == "create"


def test_create_simplified_mode_has_no_debts(client, trio):
    t = trio("simplified")
    r = create(client, t)
    assert r.status_code == 201 and r.json()["debts"] == []


def test_create_ratio_and_exact(client, trio):
    t = trio()
    a, b = t["a"]["user_id"], t["b"]["user_id"]
    r = create(client, t, amount="300", method="ratio",
               splits=[{"user_id": a, "weight": 1}, {"user_id": b, "weight": 2}])
    assert [(s["owed_amount"], s["weight"]) for s in r.json()["splits"]] == [("100.00", "1.0000"), ("200.00", "2.0000")]
    r = create(client, t, amount="50", method="exact",
               splits=[{"user_id": a, "owed_amount": "20"}, {"user_id": b, "owed_amount": "30"}])
    assert [s["owed_amount"] for s in r.json()["splits"]] == ["20.00", "30.00"]


def test_several_payers(client, trio):
    t = trio()
    a, b, c = t["a"]["user_id"], t["b"]["user_id"], t["c"]["user_id"]
    r = create(client, t, amount="90", payers=[{"user_id": a, "paid_amount": "60"}, {"user_id": b, "paid_amount": "30"}])
    assert r.status_code == 201
    assert [(d["creditor_id"], d["debtor_id"], d["amount"]) for d in r.json()["debts"]] == [(a, c, "30.00")]


@pytest.mark.parametrize("kw,message", [
    ({"method": "exact", "splits": "EXACT_WRONG_TOTAL"}, "add up to"),
    ({"payers": "PAID_TOO_LITTLE"}, "paid 100"),
    ({"payers": "SAME_PAYER_TWICE"}, "only once among the payers"),
    ({"currency": "XXX"}, "Unknown or inactive currency"),
    ({"category_id": 999}, "Unknown or inactive category"),
    ({"currency": "JPY", "amount": "10.5"}, "decimal places"),
    ({"amount": "1000000000000"}, "less than"),  # too big for NUMERIC(14,2): 422, not 500
])
def test_create_rejects_bad_input(client, trio, kw, message):
    t = trio()
    a, b = t["a"]["user_id"], t["b"]["user_id"]
    special = {
        "EXACT_WRONG_TOTAL": [{"user_id": a, "owed_amount": "100"}, {"user_id": b, "owed_amount": "100"}],
        "PAID_TOO_LITTLE": [{"user_id": a, "paid_amount": "100"}],
        "SAME_PAYER_TWICE": [{"user_id": a, "paid_amount": "150"}, {"user_id": a, "paid_amount": "150"}],
    }
    kw = {k: special.get(v, v) if isinstance(v, str) else v for k, v in kw.items()}
    if "currency" in kw and kw["currency"] == "JPY":
        kw["payers"] = [{"user_id": a, "paid_amount": kw["amount"]}]
    r = create(client, t, **kw)
    assert r.status_code == 422, r.text
    assert message in str(r.json()["detail"])


def test_inactive_currency_can_not_be_chosen(client, db, trio):
    t = trio()
    db.execute("UPDATE currencies SET is_active = FALSE WHERE code = 'THB'")
    try:
        r = create(client, t, currency="THB")
        assert r.status_code == 422 and "inactive currency" in r.json()["detail"]
    finally:
        db.execute("UPDATE currencies SET is_active = TRUE WHERE code = 'THB'")


def test_splitter_must_be_a_current_member(client, make_user, trio):
    t = trio()
    outsider = make_user("outsider")
    r = create(client, t, splits=[{"user_id": t["a"]["user_id"]}, {"user_id": outsider["user_id"]}])
    assert r.status_code == 422 and "not a current member" in r.json()["detail"]   # rule R3
    client.delete(f"/api/groups/{t['group']}/members/me", headers=t["c"]["headers"])
    r = create(client, t)                                                          # carol left (D5)
    assert r.status_code == 422 and "not a current member" in r.json()["detail"]


def test_non_member_gets_404(client, make_user, trio):
    t = trio()
    eid = create(client, t).json()["expense_id"]
    outsider = make_user("outsider")
    h = outsider["headers"]
    assert client.get(f"/api/groups/{t['group']}/expenses", headers=h).status_code == 404
    assert client.post(f"/api/groups/{t['group']}/expenses", headers=h, json=body(t)).status_code == 404
    assert client.get(f"/api/expenses/{eid}", headers=h).status_code == 404
    assert client.put(f"/api/expenses/{eid}", headers=h, json={**body(t), "version": 1}).status_code == 404
    assert client.delete(f"/api/expenses/{eid}", headers=h).status_code == 404
    assert client.get("/api/expenses/999999999", headers=t["a"]["headers"]).status_code == 404


# ── list ────────────────────────────────────────────────────────────────────

def test_list_newest_first_with_paging_and_deleted_flag(client, trio):
    t = trio()
    h = t["a"]["headers"]
    ids = [create(client, t, expense_date=f"2026-12-0{d}").json()["expense_id"] for d in (1, 3, 2)]
    client.delete(f"/api/expenses/{ids[0]}", headers=h)
    url = f"/api/groups/{t['group']}/expenses"
    rows = client.get(url, headers=h).json()
    assert [r["expense_id"] for r in rows] == [ids[1], ids[2], ids[0]]          # by date, newest first
    assert [r["is_deleted"] for r in rows] == [False, False, True]
    assert all(r["payers"] and r["splits"] for r in rows)
    assert [r["expense_id"] for r in client.get(url + "?include_deleted=false", headers=h).json()] == [ids[1], ids[2]]
    assert [r["expense_id"] for r in client.get(url + "?limit=1&offset=1", headers=h).json()] == [ids[2]]


# ── edit ────────────────────────────────────────────────────────────────────

def test_edit_non_money_fields_keeps_debts(client, db, trio):
    t = trio()
    e = create(client, t).json()
    r = client.put(f"/api/expenses/{e['expense_id']}", headers=t["b"]["headers"],
                   json={**body(t), "title": "Lunch", "notes": "cash", "version": 1})
    assert r.status_code == 200, r.text
    new = r.json()
    assert (new["title"], new["notes"], new["version"]) == ("Lunch", "cash", 2)
    assert [d["debt_id"] for d in new["debts"]] == [d["debt_id"] for d in e["debts"]]   # untouched
    assert audit(db, e["expense_id"])[-1] == ("update", {"changed": ["title", "notes"]})


def test_edit_money_regenerates_debts(client, db, trio):
    t = trio()
    e = create(client, t).json()
    a, b = t["a"]["user_id"], t["b"]["user_id"]
    r = client.put(f"/api/expenses/{e['expense_id']}", headers=t["a"]["headers"],
                   json={**body(t, amount="200", splits=[{"user_id": a}, {"user_id": b}]), "version": 1})
    assert r.status_code == 200, r.text
    assert [(d["creditor_id"], d["debtor_id"], d["amount"]) for d in r.json()["debts"]] == [(a, b, "100.00")]
    assert audit(db, e["expense_id"])[-1] == ("update", {"changed": ["amounts/people"]})


def test_stale_version_is_a_conflict(client, trio):
    t = trio()
    eid = create(client, t).json()["expense_id"]
    first = client.put(f"/api/expenses/{eid}", headers=t["a"]["headers"], json={**body(t), "title": "A", "version": 1})
    second = client.put(f"/api/expenses/{eid}", headers=t["b"]["headers"], json={**body(t), "title": "B", "version": 1})
    assert first.status_code == 200
    assert second.status_code == 409 and "Reload" in second.json()["detail"]
    assert client.get(f"/api/expenses/{eid}", headers=t["a"]["headers"]).json()["title"] == "A"   # not overwritten


def test_d1_with_repayments_only_non_money_edits(client, db, trio):
    t = trio()
    e = create(client, t).json()
    repay(db, t, e["debts"][0])
    url, h = f"/api/expenses/{e['expense_id']}", t["a"]["headers"]
    assert client.get(url, headers=h).json()["has_repayments"] is True
    money = client.put(url, headers=h, json={**body(t, amount="600"), "version": 1})
    assert money.status_code == 409 and "has repayments" in money.json()["detail"]
    ok = client.put(url, headers=h, json={**body(t), "title": "Renamed", "version": 1})
    assert ok.status_code == 200 and ok.json()["debts"][0]["status"] == "settled"


def test_money_edit_allowed_again_after_repayment_is_deleted(client, db, trio):
    t = trio()
    e = create(client, t).json()
    rid = repay(db, t, e["debts"][0])
    db.execute("UPDATE repayments SET is_deleted = TRUE WHERE repayment_id = %s", (rid,))
    r = client.put(f"/api/expenses/{e['expense_id']}", headers=t["a"]["headers"],
                   json={**body(t, amount="600"), "version": 1})
    assert r.status_code == 200, r.text
    assert all(d["amount"] == "200.00" for d in r.json()["debts"])
    left = db.execute("SELECT count(*) AS n FROM repayment_allocations WHERE repayment_id = %s", (rid,)).fetchone()
    assert left["n"] == 0  # the deleted repayment's allocation went with the old debts


def test_pre_switch_expense_only_non_money_edits(client, db, trio):
    t = trio()
    e = create(client, t).json()
    db.execute("UPDATE groups SET settlement_mode = 'simplified' WHERE group_id = %s", (t["group"],))
    url, h = f"/api/expenses/{e['expense_id']}", t["a"]["headers"]
    money = client.put(url, headers=h, json={**body(t, amount="600"), "version": 1})
    assert money.status_code == 409 and "simplified" in money.json()["detail"]
    assert client.put(url, headers=h, json={**body(t), "title": "Old trip", "version": 1}).status_code == 200


def test_edit_keeps_a_member_who_left_unless_people_change(client, trio):
    t = trio()
    e = create(client, t).json()
    client.delete(f"/api/groups/{t['group']}/members/me", headers=t["c"]["headers"])
    url, h = f"/api/expenses/{e['expense_id']}", t["a"]["headers"]
    assert client.put(url, headers=h, json={**body(t), "title": "Still fine", "version": 1}).status_code == 200
    money = client.put(url, headers=h, json={**body(t, amount="600"), "version": 2})
    assert money.status_code == 422 and "not a current member" in money.json()["detail"]   # R3 / D5


# ── delete ──────────────────────────────────────────────────────────────────

def test_soft_delete(client, db, trio):
    t = trio()
    e = create(client, t).json()
    url, h = f"/api/expenses/{e['expense_id']}", t["b"]["headers"]
    assert client.delete(url, headers=h).status_code == 204
    gone = client.get(url, headers=h).json()
    assert gone["is_deleted"] is True and gone["debts"] == []             # its debts stop counting
    assert client.delete(url, headers=h).status_code == 204              # again: nothing changes
    assert [a for a, _ in audit(db, e["expense_id"])] == ["create", "delete"]
    edit = client.put(url, headers=h, json={**body(t), "version": gone["version"]})
    assert edit.status_code == 409 and "deleted" in edit.json()["detail"]


def test_delete_blocked_by_repayments(client, db, trio):
    t = trio()
    e = create(client, t).json()
    repay(db, t, e["debts"][0])
    r = client.delete(f"/api/expenses/{e['expense_id']}", headers=t["a"]["headers"])
    assert r.status_code == 409 and "repayments" in r.json()["detail"]
