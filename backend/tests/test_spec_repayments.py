"""SPEC: repayments, balances, suggestions. Owner: package B.

Contract:
  POST /api/groups/{id}/repayments  -> 201 {repayment_id, version, ...}   body = RepaymentIn
       original mode: allocations required (sum of paid_amount = amount)
  GET  /api/groups/{id}/balances    -> 200 {base_currency,
                                            balances: [{user_id, currency, balance}],   (+ = owed to them)
                                            totals:   [{user_id, amount_in_base}], rate_date}
                                            (amount_in_base null if a currency has no rate yet)
  GET  /api/groups/{id}/suggestions -> 200 [{payer_id, payee_id, currency, amount, debt_ids}]
                                            (debt_ids: original mode, the debts to allocate to, oldest first)
"""

from decimal import Decimal as D

import pytest

from .helpers import money, post_expense


@pytest.fixture
def bob_owes_alice_100(client, register, make_group, add_member):
    alice, bob = register("alice"), register("bob")
    g = make_group(alice)
    add_member(g, bob)
    post_expense(client, alice, g, amount="200", splits=[(alice, None), (bob, None)])
    debt = client.get(f"/api/groups/{g['group_id']}/debts", headers=alice.headers).json()[0]
    return g, alice, bob, debt


def repay(client, payer, payee, g, amount, debt_id=None, applied=None, currency="TWD"):
    body = {"payer_id": payer.id, "payee_id": payee.id, "currency": currency, "amount": amount,
            "repayment_date": "2026-12-02",
            "allocations": [{"debt_id": debt_id, "paid_amount": amount, "applied_amount": applied or amount}]
            if debt_id else []}
    return client.post(f"/api/groups/{g['group_id']}/repayments", json=body, headers=payer.headers)


def test_partial_repayment(client, bob_owes_alice_100):
    g, alice, bob, debt = bob_owes_alice_100
    assert repay(client, bob, alice, g, "40", debt["debt_id"]).status_code == 201
    d = client.get(f"/api/groups/{g['group_id']}/debts", headers=alice.headers).json()[0]
    assert (d["status"], money(d["remaining"])) == ("partial", D("60"))


def test_overpayment_is_422(client, bob_owes_alice_100):
    g, alice, bob, debt = bob_owes_alice_100
    assert repay(client, bob, alice, g, "150", debt["debt_id"]).status_code == 422


def test_original_mode_repayment_needs_allocation(client, bob_owes_alice_100):
    g, alice, bob, _ = bob_owes_alice_100
    assert repay(client, bob, alice, g, "50").status_code == 422


def test_balances_sum_to_zero(client, register, make_group, add_member):
    alice, bob, carol = register("alice"), register("bob"), register("carol")
    g = make_group(alice, settlement_mode="simplified")
    add_member(g, bob)
    add_member(g, carol)
    post_expense(client, alice, g, amount="300", splits=[(alice, None), (bob, None), (carol, None)])
    post_expense(client, bob, g, amount="60", splits=[(alice, None), (bob, None), (carol, None)])
    body = client.get(f"/api/groups/{g['group_id']}/balances", headers=alice.headers).json()
    bal = {b["user_id"]: money(b["balance"]) for b in body["balances"] if b["currency"] == "TWD"}
    assert sum(bal.values()) == 0
    assert bal[alice.id] == D("180")  # paid 300, owes 100 + 20


def test_suggestions_settle_everyone(client, register, make_group, add_member):
    alice, bob, carol = register("alice"), register("bob"), register("carol")
    g = make_group(alice, settlement_mode="simplified")
    add_member(g, bob)
    add_member(g, carol)
    post_expense(client, alice, g, amount="300", splits=[(alice, None), (bob, None), (carol, None)])
    sugg = client.get(f"/api/groups/{g['group_id']}/suggestions", headers=bob.headers).json()
    paid_to_alice = sum(money(s["amount"]) for s in sugg if s["payee_id"] == alice.id)
    assert paid_to_alice == D("200")
    assert len(sugg) <= 2  # at most n - 1 payments
