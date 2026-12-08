"""Repayment endpoints (backend: routers/repayments.py)."""

import pytest


def expense(client, t, amount, who="a", splitters="abc", currency="TWD"):
    """Expense paid in full by `who`, shared equally by `splitters`. Returns its detail (with debts)."""
    payer = t[who]["user_id"]
    r = client.post(f"/api/groups/{t['group']}/expenses", headers=t[who]["headers"], json={
        "title": f"E{amount}", "expense_date": "2026-12-01", "currency": currency, "amount": str(amount),
        "split_method": "equal", "payers": [{"user_id": payer, "paid_amount": str(amount)}],
        "splits": [{"user_id": t[k]["user_id"]} for k in splitters]})
    assert r.status_code == 201, r.text
    return r.json()


def debt_of(e, t, debtor):
    return next(d for d in e["debts"] if d["debtor_id"] == t[debtor]["user_id"])


def repayment(t, payer, payee, amount, allocations, currency="TWD", **extra):
    return {"payer_id": t[payer]["user_id"], "payee_id": t[payee]["user_id"], "currency": currency,
            "amount": str(amount), "repayment_date": "2026-12-05",
            "allocations": [{"debt_id": d, "paid_amount": str(p), "applied_amount": str(a)} for d, p, a in allocations],
            **extra}


def post(client, t, body, who="b"):
    return client.post(f"/api/groups/{t['group']}/repayments", headers=t[who]["headers"], json=body)


def debt_status(client, t, e, debtor):
    detail = client.get(f"/api/expenses/{e['expense_id']}", headers=t["a"]["headers"]).json()
    d = debt_of(detail, t, debtor)
    return d["status"], d["remaining"]


# ── create: original mode ───────────────────────────────────────────────────

def test_repay_a_whole_debt(client, db, trio):
    t = trio()
    e = expense(client, t, 300)                       # bob and carol each owe alice 100
    d = debt_of(e, t, "b")["debt_id"]
    r = post(client, t, repayment(t, "b", "a", 100, [(d, 100, 100)]))
    assert r.status_code == 201, r.text
    rep = r.json()
    assert (rep["amount"], rep["version"], rep["is_deleted"]) == ("100.00", 1, False)
    assert [(x["debt_id"], x["paid_amount"], x["applied_amount"], x["expense_title"]) for x in rep["allocations"]] == [
        (d, "100.00", "100.00", "E300")]
    assert debt_status(client, t, e, "b") == ("settled", "0.00")
    assert debt_status(client, t, e, "c") == ("unpaid", "100.00")
    assert db.execute("SELECT action FROM audit_logs WHERE entity_type = 'repayment' AND entity_id = %s",
                      (str(rep["repayment_id"]),)).fetchone()["action"] == "create"


def test_one_repayment_settles_several_debts_partly(client, trio):
    t = trio()
    e1, e2 = expense(client, t, 200, splitters="ab"), expense(client, t, 100, splitters="ab")  # bob owes 100 + 50
    d1, d2 = debt_of(e1, t, "b")["debt_id"], debt_of(e2, t, "b")["debt_id"]
    r = post(client, t, repayment(t, "b", "a", 120, [(d1, 100, 100), (d2, 20, 20)]))
    assert r.status_code == 201, r.text
    assert debt_status(client, t, e1, "b") == ("settled", "0.00")
    assert debt_status(client, t, e2, "b") == ("partial", "30.00")


def test_cross_currency_repayment(client, trio):
    t = trio()
    e = expense(client, t, 300)
    d = debt_of(e, t, "b")["debt_id"]
    r = post(client, t, repayment(t, "b", "a", "3.12", [(d, "3.12", 100)], currency="USD"))  # rate 100/3.12
    assert r.status_code == 201, r.text
    assert r.json()["allocations"][0]["debt_currency"] == "TWD"
    assert debt_status(client, t, e, "b") == ("settled", "0.00")


def test_someone_else_can_record_it(client, trio):
    t = trio()
    e = expense(client, t, 300)
    r = post(client, t, repayment(t, "b", "a", 100, [(debt_of(e, t, "b")["debt_id"], 100, 100)]), who="c")
    assert r.status_code == 201 and r.json()["created_by"] == t["c"]["user_id"]   # same rights for all members


@pytest.mark.parametrize("case,message", [
    ("same_currency_rate", "must be equal"),                 # M6
    ("over_pay", "already settled"),                         # R6 in the DB
    ("wrong_people", "is owed by user"),                     # R6, checked early
    ("other_group", "not a debt of this group"),
    ("deleted_expense", "not a debt of this group"),
    ("allocations_dont_add_up", "Allocations pay 50"),
    ("no_allocations", "say which debts"),                   # R7
    ("same_person", "must be different"),
    ("debt_twice", "only once"),
    ("too_many_decimals", "decimal places"),
])
def test_create_rejects(client, trio, case, message):
    t = trio()
    e = expense(client, t, 300)
    d = debt_of(e, t, "b")["debt_id"]
    body = {
        "same_currency_rate": lambda: repayment(t, "b", "a", 90, [(d, 90, 100)]),
        "over_pay": lambda: repayment(t, "b", "a", 150, [(d, 150, 150)]),
        "wrong_people": lambda: repayment(t, "c", "a", 100, [(d, 100, 100)]),
        "other_group": lambda: repayment(t, "b", "a", 10, [(debt_of(expense(client, other, 300), other, "b")["debt_id"], 10, 10)]),
        "deleted_expense": lambda: repayment(t, "b", "a", 100, [(d, 100, 100)]),
        "allocations_dont_add_up": lambda: repayment(t, "b", "a", 100, [(d, 50, 50)]),
        "no_allocations": lambda: repayment(t, "b", "a", 100, []),
        "same_person": lambda: repayment(t, "a", "a", 100, [(d, 100, 100)]),
        "debt_twice": lambda: repayment(t, "b", "a", 100, [(d, 50, 50), (d, 50, 50)]),
        "too_many_decimals": lambda: repayment(t, "b", "a", "100.001", [(d, "100.001", "100.001")]),
    }
    other = trio() if case == "other_group" else None
    if case == "deleted_expense":
        assert client.delete(f"/api/expenses/{e['expense_id']}", headers=t["a"]["headers"]).status_code == 204
    r = post(client, t, body[case]())
    assert r.status_code == 422, r.text
    assert message in str(r.json()["detail"])


# ── create: simplified mode ─────────────────────────────────────────────────

def test_simplified_mode_takes_no_allocations(client, trio):
    t = trio("simplified")
    expense(client, t, 300)
    ok = post(client, t, repayment(t, "b", "a", 100, []))
    assert ok.status_code == 201 and ok.json()["allocations"] == []
    bad = post(client, t, repayment(t, "b", "a", 100, [(1, 100, 100)]))
    assert bad.status_code == 422 and "send no allocations" in bad.json()["detail"]


def test_non_member_gets_404(client, make_user, trio):
    t = trio()
    e = expense(client, t, 300)
    rid = post(client, t, repayment(t, "b", "a", 100, [(debt_of(e, t, "b")["debt_id"], 100, 100)])).json()["repayment_id"]
    h = make_user("outsider")["headers"]
    assert client.get(f"/api/groups/{t['group']}/repayments", headers=h).status_code == 404
    assert client.get(f"/api/repayments/{rid}", headers=h).status_code == 404
    assert client.put(f"/api/repayments/{rid}", headers=h, json={**repayment(t, "b", "a", 1, []), "version": 1}).status_code == 404
    assert client.delete(f"/api/repayments/{rid}", headers=h).status_code == 404


# ── list / edit / delete ────────────────────────────────────────────────────

def test_list_newest_first_with_deleted_flag(client, trio):
    t = trio()
    e = expense(client, t, 300)
    db_, dc = debt_of(e, t, "b")["debt_id"], debt_of(e, t, "c")["debt_id"]
    r1 = post(client, t, repayment(t, "b", "a", 100, [(db_, 100, 100)], repayment_date="2026-12-02")).json()
    r2 = post(client, t, repayment(t, "c", "a", 100, [(dc, 100, 100)], repayment_date="2026-12-03"), who="c").json()
    client.delete(f"/api/repayments/{r1['repayment_id']}", headers=t["a"]["headers"])
    rows = client.get(f"/api/groups/{t['group']}/repayments", headers=t["a"]["headers"]).json()
    assert [(r["repayment_id"], r["is_deleted"]) for r in rows] == [(r2["repayment_id"], False), (r1["repayment_id"], True)]
    rows = client.get(f"/api/groups/{t['group']}/repayments?include_deleted=false", headers=t["a"]["headers"]).json()
    assert [r["repayment_id"] for r in rows] == [r2["repayment_id"]]


def test_edit_notes_keeps_allocations_and_money_edit_reallocates(client, trio):
    t = trio()
    e = expense(client, t, 300)
    d = debt_of(e, t, "b")["debt_id"]
    rep = post(client, t, repayment(t, "b", "a", 100, [(d, 100, 100)])).json()
    url, h = f"/api/repayments/{rep['repayment_id']}", t["b"]["headers"]

    notes = client.put(url, headers=h, json={**repayment(t, "b", "a", 100, [(d, 100, 100)], notes="cash"), "version": 1})
    assert notes.status_code == 200 and notes.json()["notes"] == "cash" and notes.json()["version"] == 2

    smaller = client.put(url, headers=h, json={**repayment(t, "b", "a", 60, [(d, 60, 60)]), "version": 2})
    assert smaller.status_code == 200, smaller.text
    assert debt_status(client, t, e, "b") == ("partial", "40.00")   # its own earlier 100 doesn't count against it


def test_stale_version_and_deleted_are_conflicts(client, trio):
    t = trio()
    e = expense(client, t, 300)
    d = debt_of(e, t, "b")["debt_id"]
    rep = post(client, t, repayment(t, "b", "a", 100, [(d, 100, 100)])).json()
    url = f"/api/repayments/{rep['repayment_id']}"
    body = repayment(t, "b", "a", 100, [(d, 100, 100)])
    assert client.put(url, headers=t["a"]["headers"], json={**body, "notes": "A", "version": 1}).status_code == 200
    stale = client.put(url, headers=t["b"]["headers"], json={**body, "notes": "B", "version": 1})
    assert stale.status_code == 409 and "Reload" in stale.json()["detail"]
    client.delete(url, headers=t["a"]["headers"])
    gone = client.put(url, headers=t["a"]["headers"], json={**body, "version": 3})
    assert gone.status_code == 409 and "deleted" in gone.json()["detail"]


def test_delete_reopens_the_debt_and_unblocks_the_expense(client, db, trio):
    t = trio()
    e = expense(client, t, 300)
    d = debt_of(e, t, "b")["debt_id"]
    rep = post(client, t, repayment(t, "b", "a", 100, [(d, 100, 100)])).json()
    eurl, rurl, h = f"/api/expenses/{e['expense_id']}", f"/api/repayments/{rep['repayment_id']}", t["a"]["headers"]
    assert client.delete(eurl, headers=h).status_code == 409                   # R8 while repaid
    assert client.delete(rurl, headers=h).status_code == 204
    assert client.delete(rurl, headers=h).status_code == 204                   # again: nothing changes
    assert debt_status(client, t, e, "b") == ("unpaid", "100.00")
    assert client.get(rurl, headers=h).json()["is_deleted"] is True
    assert client.delete(eurl, headers=h).status_code == 204                   # now allowed
    actions = [r["action"] for r in db.execute(
        "SELECT action FROM audit_logs WHERE entity_type = 'repayment' AND entity_id = %s ORDER BY log_id",
        (str(rep["repayment_id"]),))]
    assert actions == ["create", "delete"]


def test_pre_switch_repayment_only_date_and_notes(client, db, trio):
    t = trio()
    e = expense(client, t, 300)
    d = debt_of(e, t, "b")["debt_id"]
    rep = post(client, t, repayment(t, "b", "a", 100, [(d, 100, 100)])).json()
    db.execute("UPDATE groups SET settlement_mode = 'simplified' WHERE group_id = %s", (t["group"],))
    url, h = f"/api/repayments/{rep['repayment_id']}", t["b"]["headers"]
    money = client.put(url, headers=h, json={**repayment(t, "b", "a", 50, []), "version": 1})
    assert money.status_code == 409 and "simplified" in money.json()["detail"]
    ok = client.put(url, headers=h, json={**repayment(t, "b", "a", 100, [(d, 100, 100)], notes="old"), "version": 1})
    assert ok.status_code == 200


def test_notes_edit_after_payer_left(client, trio):
    """R3 is for new records: a notes edit must still work after the payer has left."""
    t = trio()
    e = expense(client, t, 300)
    d = debt_of(e, t, "b")["debt_id"]
    rep = post(client, t, repayment(t, "b", "a", 100, [(d, 100, 100)])).json()
    assert client.delete(f"/api/groups/{t['group']}/members/me", headers=t["b"]["headers"]).status_code == 204
    r = client.put(f"/api/repayments/{rep['repayment_id']}", headers=t["a"]["headers"],
                   json={**repayment(t, "b", "a", 100, [(d, 100, 100)], notes="cash"), "version": 1})
    assert r.status_code == 200, r.text


def test_insert_repayment_leaves_later_saves_deferred(trio):
    """insert_repayment is reused inside bigger transactions (debt transfers):
    after it, an expense must still be insertable row by row (R1 checked at COMMIT)."""
    import psycopg
    from psycopg.rows import dict_row

    from app.routers.repayments import insert_repayment
    from app.schemas import RepaymentIn

    from .conftest import TEST_URL

    t = trio(mode="simplified")
    a, b = t["a"]["user_id"], t["b"]["user_id"]
    with psycopg.connect(TEST_URL, row_factory=dict_row) as conn:
        insert_repayment(conn, t["group"], RepaymentIn(payer_id=b, payee_id=a, currency="TWD", amount="10",
                                                      repayment_date="2026-12-02"), b)
        e = conn.execute(  # header first, payers/splits after: fails here if R1 stayed IMMEDIATE
            "INSERT INTO expenses (group_id, title, expense_date, currency, amount, split_method, created_by)"
            " VALUES (%s, 'x', CURRENT_DATE, 'TWD', 10, 'exact', %s) RETURNING expense_id", (t["group"], b)
        ).fetchone()["expense_id"]
        conn.execute("INSERT INTO expense_payers VALUES (%s, %s, 10)", (e, b))
        conn.execute("INSERT INTO expense_splits (expense_id, user_id, owed_amount) VALUES (%s, %s, 10)", (e, a))
        conn.commit()
