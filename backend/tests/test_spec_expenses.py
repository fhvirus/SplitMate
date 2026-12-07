"""SPEC: expenses. Owner: package B.

Contract:
  POST   /api/groups/{id}/expenses -> 201 ExpenseOut
  GET    /api/groups/{id}/expenses -> 200 [ExpenseOut]  (deleted ones included, is_deleted = true)
  GET    /api/expenses/{eid}       -> 200 ExpenseOut
  PUT    /api/expenses/{eid}       -> 200 ExpenseOut; body = ExpenseUpdateIn (with version); stale version -> 409
  DELETE /api/expenses/{eid}       -> 204 (soft delete); has repayments -> 422
  GET    /api/groups/{id}/debts    -> 200 [{debt_id, expense_id, creditor_id, debtor_id, currency,
                                            amount, settled, remaining, status}]   (rows of v_debt_status)

  ExpenseOut = {expense_id, group_id, title, expense_date, currency, amount, split_method,
                category_id, notes, version, is_deleted,
                payers: [{user_id, paid_amount}], splits: [{user_id, owed_amount, weight}]}
"""

from decimal import Decimal as D

import pytest

from .helpers import money, post_expense
from .markers import spec


@pytest.fixture
def trio(register, make_group, add_member):
    alice, bob, carol = register("alice"), register("bob"), register("carol")
    g = make_group(alice)
    add_member(g, bob)
    add_member(g, carol)
    return g, alice, bob, carol


@spec
def test_equal_split_three_ways(client, trio):
    g, alice, bob, carol = trio
    r = post_expense(client, alice, g, amount="100", splits=[(alice, None), (bob, None), (carol, None)])
    assert r.status_code == 201
    owed = sorted(money(s["owed_amount"]) for s in r.json()["splits"])
    assert owed == [D("33.33"), D("33.33"), D("33.34")]
    assert r.json()["version"] == 1


@spec
def test_original_mode_creates_debts(client, trio):
    g, alice, bob, carol = trio
    post_expense(client, alice, g, amount="300", splits=[(alice, None), (bob, None), (carol, None)])
    debts = client.get(f"/api/groups/{g['group_id']}/debts", headers=bob.headers).json()
    assert {(d["creditor_id"], d["debtor_id"], money(d["amount"]), d["status"]) for d in debts} == {
        (alice.id, bob.id, D("100"), "unpaid"),
        (alice.id, carol.id, D("100"), "unpaid"),
    }


@spec
def test_unbalanced_exact_split_is_422(client, trio):
    g, alice, bob, _ = trio
    r = post_expense(client, alice, g, amount="300", method="exact", splits=[(alice, "100"), (bob, "100")])
    assert r.status_code == 422


@spec
def test_non_member_cannot_be_splitter(client, trio, register):
    g, alice, _, _ = trio
    outsider = register("dave")
    r = post_expense(client, alice, g, amount="100", splits=[(alice, None), (outsider, None)])
    assert r.status_code == 422


@spec
def test_edit_with_stale_version_is_409(client, trio):
    """Two people open the same expense; the second save must not overwrite the first."""
    g, alice, bob, _ = trio
    e = post_expense(client, alice, g, amount="100", splits=[(alice, None), (bob, None)]).json()
    body = {k: e[k] for k in ("title", "expense_date", "currency", "amount", "split_method")}
    body |= {"payers": e["payers"], "splits": [{"user_id": s["user_id"]} for s in e["splits"]]}

    first = client.put(f"/api/expenses/{e['expense_id']}", headers=alice.headers,
                       json=body | {"title": "Alice's edit", "version": 1})
    assert first.status_code == 200
    assert first.json()["version"] == 2

    second = client.put(f"/api/expenses/{e['expense_id']}", headers=bob.headers,
                        json=body | {"title": "Bob's edit", "version": 1})
    assert second.status_code == 409


@spec
def test_soft_delete_keeps_record(client, trio):
    g, alice, bob, _ = trio
    e = post_expense(client, alice, g, amount="100", splits=[(alice, None), (bob, None)]).json()
    assert client.delete(f"/api/expenses/{e['expense_id']}", headers=bob.headers).status_code == 204
    listed = client.get(f"/api/groups/{g['group_id']}/expenses", headers=alice.headers).json()
    assert [x["is_deleted"] for x in listed if x["expense_id"] == e["expense_id"]] == [True]
    # deleted expense no longer creates debts
    assert client.get(f"/api/groups/{g['group_id']}/debts", headers=alice.headers).json() == []
