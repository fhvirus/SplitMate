"""DB rules seen from outside: COMMIT failures -> 422, and regressions around
cross-currency repayments, the mode switch and a database restart (direct SQL on the test DB)."""

import psycopg
import pytest


def test_rule_broken_at_commit_becomes_422_and_nothing_is_saved(client, register, make_group, db):
    """Every write endpoint relies on this: a deferred rule (here R1, totals)
    fails at COMMIT -> client gets 422 with the rule's message -> rows rolled back."""
    alice = register("alice")
    g = make_group(alice)
    r = client.post(f"/api/_test/unbalanced-expense/{g['group_id']}", headers=alice.headers)
    assert r.status_code == 422
    assert "must all be equal" in r.json()["detail"]
    assert db.execute("SELECT count(*) AS n FROM expenses").fetchone()["n"] == 0


@pytest.fixture
def debt_of_100(register, make_group, add_member, db):
    """Original-mode group; bob owes alice 100 TWD (debt_id returned)."""
    alice, bob = register("alice"), register("bob")
    g = make_group(alice)
    add_member(g, bob)
    with db.transaction():
        e = db.execute(
            "INSERT INTO expenses (group_id, title, expense_date, currency, amount, split_method, created_by)"
            " VALUES (%s, 'Dinner', CURRENT_DATE, 'TWD', 200, 'equal', %s) RETURNING expense_id",
            (g["group_id"], alice.id),
        ).fetchone()["expense_id"]
        db.execute("INSERT INTO expense_payers VALUES (%s, %s, 200)", (e, alice.id))
        db.execute("INSERT INTO expense_splits (expense_id, user_id, owed_amount) VALUES (%s,%s,100),(%s,%s,100)",
                   (e, alice.id, e, bob.id))
        debt = db.execute("INSERT INTO debt_items (expense_id, creditor_id, debtor_id, amount)"
                          " VALUES (%s, %s, %s, 100) RETURNING debt_id", (e, alice.id, bob.id)).fetchone()["debt_id"]
    return {"group_id": g["group_id"], "alice": alice, "bob": bob, "debt_id": debt}


def _expense_with_debt(db, group_id, creditor, debtor, currency, total):
    """Creditor pays `total`, split 50/50 with debtor -> debtor owes half. Returns debt_id."""
    with db.transaction():
        e = db.execute(
            "INSERT INTO expenses (group_id, title, expense_date, currency, amount, split_method, created_by)"
            " VALUES (%s, 'x', CURRENT_DATE, %s, %s, 'equal', %s) RETURNING expense_id",
            (group_id, currency, total, creditor.id),
        ).fetchone()["expense_id"]
        db.execute("INSERT INTO expense_payers VALUES (%s, %s, %s)", (e, creditor.id, total))
        db.execute("INSERT INTO expense_splits (expense_id, user_id, owed_amount) VALUES (%s,%s,%s),(%s,%s,%s)",
                   (e, creditor.id, total / 2, e, debtor.id, total / 2))
        return db.execute("INSERT INTO debt_items (expense_id, creditor_id, debtor_id, amount)"
                          " VALUES (%s, %s, %s, %s) RETURNING debt_id",
                          (e, creditor.id, debtor.id, total / 2)).fetchone()["debt_id"]


def _repay(db, group_id, payer, payee, currency, allocations):
    """allocations: [(debt_id, paid_amount, applied_amount)]. Returns repayment_id."""
    with db.transaction():
        rid = db.execute(
            "INSERT INTO repayments (group_id, payer_id, payee_id, currency, amount, repayment_date, created_by)"
            " VALUES (%s, %s, %s, %s, %s, CURRENT_DATE, %s) RETURNING repayment_id",
            (group_id, payer.id, payee.id, currency, sum(p for _, p, _ in allocations), payer.id),
        ).fetchone()["repayment_id"]
        for debt_id, paid, applied in allocations:
            db.execute("INSERT INTO repayment_allocations VALUES (%s, %s, %s, %s)", (rid, debt_id, paid, applied))
        return rid


def _nonzero_balances(db, group_id):
    return db.execute("SELECT user_id, currency, balance FROM v_member_balances"
                      " WHERE group_id = %s AND balance <> 0", (group_id,)).fetchall()


def test_cross_currency_repayment_zeroes_balances(debt_of_100, db):
    """Bob settles a 100 TWD debt by paying 3.12 USD -> nobody owes anything,
    in TWD or USD (regression: used to show -100 TWD / +3.12 USD)."""
    d = debt_of_100
    _repay(db, d["group_id"], d["bob"], d["alice"], "USD", [(d["debt_id"], 3.12, 100)])
    assert _nonzero_balances(db, d["group_id"]) == []


def test_owing_usd_and_twd_paid_in_one_twd_repayment(register, make_group, add_member, db):
    """Bob owes Alice 10 USD and 10 TWD and pays 330 TWD once (320 for the USD debt)."""
    alice, bob = register("alice"), register("bob")
    g = make_group(alice)
    add_member(g, bob)
    usd = _expense_with_debt(db, g["group_id"], alice, bob, "USD", 20)
    twd = _expense_with_debt(db, g["group_id"], alice, bob, "TWD", 20)

    _repay(db, g["group_id"], bob, alice, "TWD", [(usd, 320, 10), (twd, 10, 10)])

    statuses = db.execute("SELECT status FROM v_debt_status WHERE group_id = %s", (g["group_id"],)).fetchall()
    assert [s["status"] for s in statuses] == ["settled", "settled"]
    assert _nonzero_balances(db, g["group_id"]) == []


def test_restore_pre_switch_repayment_after_switch(debt_of_100, db):
    """A repayment made in original mode can be deleted and restored after the
    group switched to simplified (regression: restore used to be rejected)."""
    d = debt_of_100
    rid = _repay(db, d["group_id"], d["bob"], d["alice"], "TWD", [(d["debt_id"], 100, 100)])
    db.execute("UPDATE groups SET settlement_mode = 'simplified' WHERE group_id = %s", (d["group_id"],))

    db.execute("UPDATE repayments SET is_deleted = TRUE WHERE repayment_id = %s", (rid,))
    status = lambda: db.execute("SELECT status FROM v_debt_status WHERE debt_id = %s",  # noqa: E731
                                (d["debt_id"],)).fetchone()["status"]
    assert status() == "unpaid"
    db.execute("UPDATE repayments SET is_deleted = FALSE WHERE repayment_id = %s", (rid,))
    assert status() == "settled"
    assert _nonzero_balances(db, d["group_id"]) == []


def test_new_allocations_still_blocked_after_switch(debt_of_100, db):
    """The fix only relaxes re-checks: a NEW allocation in a simplified group is still rejected."""
    d = debt_of_100
    db.execute("UPDATE groups SET settlement_mode = 'simplified' WHERE group_id = %s", (d["group_id"],))
    with pytest.raises(psycopg.errors.CheckViolation, match="original-mode"):
        _repay(db, d["group_id"], d["bob"], d["alice"], "TWD", [(d["debt_id"], 50, 50)])


# ── a member who left can't get a new balance (audit 2026-12-10) ─────────────
# Deleting or re-pricing a record moves the balances of everyone on it. Someone
# who left could never settle that (R3 keeps them off new records), so R3 now
# also covers these changes.

def _left_after_repaying(client, trio):
    from .test_balances import expense
    t = trio(mode="simplified")
    e = expense(client, t, 20, splitters="ab")                       # bob owes alice 10
    r = client.post(f"/api/groups/{t['group']}/repayments", headers=t["b"]["headers"], json={
        "payer_id": t["b"]["user_id"], "payee_id": t["a"]["user_id"], "currency": "TWD",
        "amount": "10", "repayment_date": "2026-12-02", "allocations": []}).json()
    assert client.delete(f"/api/groups/{t['group']}/members/me", headers=t["b"]["headers"]).status_code == 204
    return t, e, r


def test_left_member_blocks_deleting_their_repayment_or_expense(client, trio):
    t, e, r = _left_after_repaying(client, trio)
    h = t["a"]["headers"]
    for url in (f"/api/repayments/{r['repayment_id']}", f"/api/expenses/{e['expense_id']}"):
        d = client.delete(url, headers=h)
        assert d.status_code == 422 and d.json()["detail"].startswith("bob is not a current member"), url


def test_left_member_who_paid_their_share_does_not_block_delete(client, trio):
    """Carol paid exactly her share, so deleting the expense doesn't change her balance."""
    t = trio(mode="simplified")
    a, c = t["a"]["user_id"], t["c"]["user_id"]
    r = client.post(f"/api/groups/{t['group']}/expenses", headers=t["a"]["headers"], json={
        "title": "Dinner", "expense_date": "2026-12-01", "currency": "TWD", "amount": "300", "split_method": "equal",
        "payers": [{"user_id": a, "paid_amount": "200"}, {"user_id": c, "paid_amount": "100"}],
        "splits": [{"user_id": t[k]["user_id"]} for k in "abc"]})
    assert r.status_code == 201, r.text
    assert client.delete(f"/api/groups/{t['group']}/members/me", headers=t["c"]["headers"]).status_code == 204
    assert client.delete(f"/api/expenses/{r.json()['expense_id']}", headers=t["a"]["headers"]).status_code == 204


def test_left_member_blocks_repricing_but_not_notes(client, trio):
    t, _, r = _left_after_repaying(client, trio)
    url, h = f"/api/repayments/{r['repayment_id']}", t["a"]["headers"]
    body = {"payer_id": t["b"]["user_id"], "payee_id": t["a"]["user_id"], "currency": "TWD",
            "repayment_date": "2026-12-02", "allocations": []}
    assert client.put(url, headers=h, json={**body, "amount": "10", "notes": "cash", "version": 1}).status_code == 200
    assert client.put(url, headers=h, json={**body, "amount": "5", "version": 2}).status_code == 422


def test_left_member_blocks_deleting_their_exchange(client, trio):
    t = trio(mode="simplified")
    x = client.post(f"/api/groups/{t['group']}/exchanges", headers=t["a"]["headers"], json={
        "user_a_id": t["a"]["user_id"], "user_b_id": t["c"]["user_id"], "from_currency": "TWD", "from_amount": "320",
        "to_currency": "USD", "to_amount": "10", "rate_source": "manual", "exchange_date": "2026-12-02"}).json()
    # carol's TWD/USD balances aren't 0, so she settles both with alice before leaving
    for cur, amt, payer, payee in (("TWD", "320", "c", "a"), ("USD", "10", "a", "c")):
        assert client.post(f"/api/groups/{t['group']}/repayments", headers=t["a"]["headers"], json={
            "payer_id": t[payer]["user_id"], "payee_id": t[payee]["user_id"], "currency": cur, "amount": amt,
            "repayment_date": "2026-12-03", "allocations": []}).status_code == 201
    assert client.delete(f"/api/groups/{t['group']}/members/me", headers=t["c"]["headers"]).status_code == 204
    assert client.delete(f"/api/exchanges/{x['exchange_id']}", headers=t["a"]["headers"]).status_code == 422


def test_currency_decimals_fit_the_money_columns(client, register, db):
    """Money is NUMERIC(14,2): a 3-decimal currency (KWD) would be silently rounded."""
    op = register("olivia", role="operator")
    r = client.post("/api/admin/currencies", json={"code": "KWD", "name": "Dinar", "minor_unit": 3}, headers=op.headers)
    assert r.status_code == 422
    with pytest.raises(psycopg.errors.CheckViolation):
        db.execute("INSERT INTO currencies (code, name, minor_unit) VALUES ('KWD', 'Dinar', 3)")
def test_first_request_after_database_restart_works(client, register, db):
    """A Postgres restart closes the app's pooled connections. The pool must
    notice and reconnect, not hand a dead connection to the next request (500)."""
    alice = register("alice")
    assert client.get("/api/auth/me", headers=alice.headers).status_code == 200
    db.execute("SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
               "WHERE datname = current_database() AND pid <> pg_backend_pid()")
    assert client.get("/api/auth/me", headers=alice.headers).status_code == 200
