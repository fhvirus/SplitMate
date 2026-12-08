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
    gid = make_group(alice)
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
