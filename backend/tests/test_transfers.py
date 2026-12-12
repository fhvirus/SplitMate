"""Debt transfers (routers/transfers.py, rule R9): all or nothing across two groups."""

from .helpers import post_expense


def setup(client, register, make_group, add_member, target_members=("bob",)):
    alice, bob = register("alice"), register("bob")
    trip, flat = make_group(alice, group_name="Trip"), make_group(alice, group_name="Flat")
    add_member(trip, bob)
    if "bob" in target_members:
        add_member(flat, bob)
    post_expense(client, alice, trip, amount="200", splits=[(alice, None), (bob, None)])
    debt = client.get(f"/api/groups/{trip['group_id']}/debts", headers=alice.headers).json()[0]
    body = {"source_group_id": trip["group_id"], "target_group_id": flat["group_id"],
            "debtor_id": bob.id, "creditor_id": alice.id,
            "source": {"payer_id": bob.id, "payee_id": alice.id, "currency": "TWD", "amount": "100",
                       "repayment_date": "2026-12-03",
                       "allocations": [{"debt_id": debt["debt_id"], "paid_amount": "100", "applied_amount": "100"}]},
            "target_currency": "TWD", "target_amount": "100", "target_date": "2026-12-03"}
    return alice, bob, trip, flat, body


def test_transfer_creates_debt_in_target_and_locks_both_halves(client, register, make_group, add_member):
    alice, bob, trip, flat, body = setup(client, register, make_group, add_member)
    r = client.post("/api/transfers", headers=alice.headers, json=body)
    assert r.status_code == 201, r.text
    ids = r.json()
    debts = client.get(f"/api/groups/{flat['group_id']}/debts", headers=alice.headers).json()
    assert [(d["debtor_id"], d["creditor_id"], d["amount"]) for d in debts] == [(bob.id, alice.id, "100.00")]
    # neither half can be deleted on its own
    assert client.delete(f"/api/repayments/{ids['repayment_id']}", headers=alice.headers).status_code == 409
    assert client.delete(f"/api/expenses/{ids['expense_id']}", headers=alice.headers).status_code == 409


def test_failed_transfer_saves_nothing(client, register, make_group, add_member, db):
    alice, bob, trip, flat, body = setup(client, register, make_group, add_member, target_members=())
    r = client.post("/api/transfers", headers=alice.headers, json=body)   # bob is not in the target group
    assert r.status_code == 422, r.text
    for table in ("debt_transfers", "repayments"):
        assert db.execute(f"SELECT count(*) AS n FROM {table}").fetchone()["n"] == 0


def test_transfer_must_repay_debtor_to_creditor(client, register, make_group, add_member):
    alice, bob, trip, flat, body = setup(client, register, make_group, add_member)
    body["creditor_id"] = bob.id
    body["debtor_id"] = alice.id
    assert client.post("/api/transfers", headers=alice.headers, json=body).status_code == 422
