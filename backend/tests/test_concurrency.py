"""Races between two clients, run with two real database connections.

Delete an expense while someone repays it (rules R6 + R8, db/constraints.sql):
whichever transaction locks first wins, and the other one is rejected.
"""

import threading
import time

import psycopg
import pytest

from .conftest import TEST_URL


@pytest.fixture
def debt(client, db, make_user, make_group):
    """An original-mode group where bob owes alice 50 (expense 100 split equally)."""
    alice, bob = make_user("alice"), make_user("bob")
    gid = make_group(alice)["group_id"]
    client.post(f"/api/groups/{gid}/members/me", headers=bob["headers"])
    a, b = alice["user_id"], bob["user_id"]
    with db.transaction():
        eid = db.execute(
            """INSERT INTO expenses (group_id, title, expense_date, currency, amount, split_method, created_by)
               VALUES (%s, 'Dinner', CURRENT_DATE, 'TWD', 100, 'equal', %s) RETURNING expense_id""", (gid, a),
        ).fetchone()["expense_id"]
        db.execute("INSERT INTO expense_payers VALUES (%s, %s, 100)", (eid, a))
        db.execute("INSERT INTO expense_splits (expense_id, user_id, owed_amount) VALUES (%s, %s, 50), (%s, %s, 50)",
                   (eid, a, eid, b))
        did = db.execute("INSERT INTO debt_items (expense_id, creditor_id, debtor_id, amount) VALUES (%s, %s, %s, 50) "
                         "RETURNING debt_id", (eid, a, b)).fetchone()["debt_id"]
    return {"group": gid, "alice": a, "bob": b, "expense": eid, "debt": did}


def repay(conn, d):
    rid = conn.execute(
        """INSERT INTO repayments (group_id, payer_id, payee_id, currency, amount, repayment_date, created_by)
           VALUES (%s, %s, %s, 'TWD', 50, CURRENT_DATE, %s) RETURNING repayment_id""",
        (d["group"], d["bob"], d["alice"], d["bob"]),
    ).fetchone()[0]
    conn.execute("INSERT INTO repayment_allocations VALUES (%s, %s, 50, 50)", (rid, d["debt"]))


def delete_expense(conn, d):
    conn.execute("UPDATE expenses SET is_deleted = TRUE WHERE expense_id = %s", (d["expense"],))


def leave_bob(conn, d):
    conn.execute("UPDATE group_members SET left_at = now() WHERE group_id = %s AND user_id = %s", (d["group"], d["bob"]))


def switch_to_simplified(conn, d):
    conn.execute("UPDATE groups SET settlement_mode = 'simplified' WHERE group_id = %s", (d["group"],))


def add_expense_shared_with_bob(conn, d):
    """Another 100 dinner paid by alice and shared with bob, with its debt (original mode)."""
    eid = conn.execute(
        """INSERT INTO expenses (group_id, title, expense_date, currency, amount, split_method, created_by)
           VALUES (%s, 'Lunch', CURRENT_DATE, 'TWD', 100, 'equal', %s) RETURNING expense_id""", (d["group"], d["alice"]),
    ).fetchone()[0]
    conn.execute("INSERT INTO expense_payers VALUES (%s, %s, 100)", (eid, d["alice"]))
    conn.execute("INSERT INTO expense_splits (expense_id, user_id, owed_amount) VALUES (%s, %s, 50), (%s, %s, 50)",
                 (eid, d["alice"], eid, d["bob"]))
    conn.execute("INSERT INTO debt_items (expense_id, creditor_id, debtor_id, amount) VALUES (%s, %s, %s, 50)",
                 (eid, d["alice"], d["bob"]))


def race(first, second, d):
    """`first` runs and holds its transaction open; `second` starts in another
    thread and must wait for it. Then `first` commits. Returns second's error."""
    errors = []

    def run_second():
        with psycopg.connect(TEST_URL) as conn:
            try:
                second(conn, d)
                conn.commit()
            except psycopg.Error as exc:
                errors.append(exc)

    with psycopg.connect(TEST_URL) as conn1:
        first(conn1, d)
        t = threading.Thread(target=run_second)
        t.start()
        time.sleep(0.5)
        assert t.is_alive(), "second transaction should be waiting for the first one's lock"
        conn1.commit()
    t.join(timeout=10)
    assert not t.is_alive()
    return errors[0] if errors else None


def test_delete_first_then_repay_is_rejected(debt, db):
    err = race(delete_expense, repay, debt)
    assert isinstance(err, psycopg.errors.CheckViolation) and "is deleted" in str(err)
    assert db.execute("SELECT count(*) AS n FROM repayment_allocations WHERE debt_id = %s",
                      (debt["debt"],)).fetchone()["n"] == 0


def test_repay_first_then_delete_is_rejected(debt, db):
    err = race(repay, delete_expense, debt)
    assert isinstance(err, psycopg.errors.CheckViolation) and "has repayments" in str(err)
    assert db.execute("SELECT is_deleted FROM expenses WHERE expense_id = %s",
                      (debt["expense"],)).fetchone()["is_deleted"] is False


def test_two_repayments_of_the_same_debt_at_once(debt, db):
    """Both try to pay the whole 50. The second waits for the first (R6 locks the
    debt row), then sees it already settled and is rejected: no over-payment."""
    err = race(repay, repay, debt)
    assert isinstance(err, psycopg.errors.CheckViolation) and "already settled" in str(err)
    paid = db.execute("SELECT settled FROM v_debt_status WHERE debt_id = %s", (debt["debt"],)).fetchone()["settled"]
    assert paid == 50


def test_leave_first_then_add_them_is_rejected(debt, db):
    """R3: bob leaves while alice saves an expense shared with him. She waits, then sees he left."""
    delete_expense(db, debt)  # bob's 50 debt goes away, so he may leave (R11)
    err = race(leave_bob, add_expense_shared_with_bob, debt)
    assert isinstance(err, psycopg.errors.CheckViolation) and "not a current member" in str(err)


def test_switch_first_then_add_debt_is_rejected(debt):
    """R5: the group switches to simplified while an expense with a debt is saved: no debt after the switch."""
    err = race(switch_to_simplified, add_expense_shared_with_bob, debt)
    assert isinstance(err, psycopg.errors.CheckViolation) and "only created in original-mode" in str(err)


def test_add_first_then_leave_is_rejected(debt, db):
    """R11: alice saves an expense shared with bob while he leaves. His leave waits,
    then counts the new debt and is rejected."""
    delete_expense(db, debt)
    err = race(add_expense_shared_with_bob, leave_bob, debt)
    assert isinstance(err, psycopg.errors.CheckViolation) and "unsettled balance" in str(err)


def test_switch_while_saving_an_expense(client, trio):
    """A member switches to simplified while another saves an expense. The save
    waits for the switch, then sees the new mode: saved without debts (not a 422)."""
    t = trio()
    body = {"title": "Dinner", "expense_date": "2026-12-01", "currency": "TWD", "amount": "300",
            "split_method": "equal", "payers": [{"user_id": t["a"]["user_id"], "paid_amount": "300"}],
            "splits": [{"user_id": t[k]["user_id"]} for k in "abc"]}
    result = {}
    with psycopg.connect(TEST_URL) as conn1:
        switch_to_simplified(conn1, {"group": t["group"]})
        save = threading.Thread(target=lambda: result.update(
            r=client.post(f"/api/groups/{t['group']}/expenses", headers=t["a"]["headers"], json=body)))
        save.start()
        time.sleep(0.5)
        assert save.is_alive(), "the save should wait for the switch"
        conn1.commit()
    save.join(timeout=10)
    assert result["r"].status_code == 201, result["r"].text
    assert result["r"].json()["debts"] == []
