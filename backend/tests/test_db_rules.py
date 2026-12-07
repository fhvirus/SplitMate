"""Database rules (db/constraints.sql) and how the API reports them."""

import threading
from pathlib import Path

import psycopg
import pytest

from .conftest import TEST_DB_URL

REPO = Path(__file__).resolve().parents[2]


def test_sql_consistency_suite(db):
    """Runs db/tests/consistency_test.sql (16 cases). Every NOTICE must be PASS."""
    notices = []
    db.add_notice_handler(lambda d: notices.append(d.message_primary))
    db.execute((REPO / "db/tests/consistency_test.sql").read_text())
    failed = [n for n in notices if not n.startswith("PASS")]
    assert not failed, "\n".join(failed)
    assert len(notices) == 16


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


def test_two_simultaneous_repayments_cannot_overpay(debt_of_100):
    """Concurrency: two clients each repay 60 of the same 100 debt at the same time.
    Rule R6 locks the debt row, so the second waits for the first, then is rejected."""
    d = debt_of_100
    barrier = threading.Barrier(2)
    results = []

    def repay():
        try:
            with psycopg.connect(TEST_DB_URL) as conn:  # its own transaction
                barrier.wait()
                rid = conn.execute(
                    "INSERT INTO repayments (group_id, payer_id, payee_id, currency, amount, repayment_date, created_by)"
                    " VALUES (%s, %s, %s, 'TWD', 60, CURRENT_DATE, %s) RETURNING repayment_id",
                    (d["group_id"], d["bob"].id, d["alice"].id, d["bob"].id),
                ).fetchone()[0]
                conn.execute("INSERT INTO repayment_allocations VALUES (%s, %s, 60, 60)", (rid, d["debt_id"]))
            results.append("ok")
        except psycopg.errors.CheckViolation:
            results.append("rejected")

    threads = [threading.Thread(target=repay) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=10)

    assert sorted(results) == ["ok", "rejected"]


def test_settled_amount_never_exceeds_debt(debt_of_100, db):
    d = debt_of_100
    with pytest.raises(psycopg.errors.CheckViolation), db.transaction():
        rid = db.execute(
            "INSERT INTO repayments (group_id, payer_id, payee_id, currency, amount, repayment_date, created_by)"
            " VALUES (%s, %s, %s, 'TWD', 150, CURRENT_DATE, %s) RETURNING repayment_id",
            (d["group_id"], d["bob"].id, d["alice"].id, d["bob"].id),
        ).fetchone()["repayment_id"]
        db.execute("INSERT INTO repayment_allocations VALUES (%s, %s, 150, 150)", (rid, d["debt_id"]))


# ── mode switch & cross-currency repayments ──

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
