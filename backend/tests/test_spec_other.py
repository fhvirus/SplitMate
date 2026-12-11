"""SPEC: exchanges, transfers, my records, operator. Owner: package C.

Contract:
  POST  /api/groups/{id}/exchanges  -> 201 ExchangeOut {exchange_id, ..., rate}; original-mode group -> 422
  GET   /api/groups/{id}/exchanges  -> 200 [ExchangeOut];  DELETE /api/exchanges/{id} -> 204 (soft)
  POST  /api/transfers              -> 201 {transfer_id, repayment_id, expense_id}
  GET   /api/me/records?group_id=   -> 200 [{type: 'expense'|'repayment'|'exchange', record_id, group_id, group_name,
                                              record_date, title, currency, amount, my_net, is_deleted}]
  PATCH /api/admin/users/{id}/status -> 200 UserOut
  POST  /api/admin/currencies       -> 201; body {code, name, minor_unit}
"""

from .helpers import post_expense
from .markers import spec


def exchange_body(a, b):
    return {"user_a_id": a.id, "user_b_id": b.id, "from_currency": "USD", "from_amount": "10",
            "to_currency": "TWD", "to_amount": "320", "rate_source": "manual", "exchange_date": "2026-12-02"}


def test_exchange_in_simplified_group(client, register, make_group, add_member):
    alice, bob = register("alice"), register("bob")
    g = make_group(alice, settlement_mode="simplified")
    add_member(g, bob)
    r = client.post(f"/api/groups/{g['group_id']}/exchanges", json=exchange_body(alice, bob), headers=alice.headers)
    assert r.status_code == 201


def test_exchange_in_original_group_is_422(client, register, make_group, add_member):
    alice, bob = register("alice"), register("bob")
    g = make_group(alice)
    add_member(g, bob)
    r = client.post(f"/api/groups/{g['group_id']}/exchanges", json=exchange_body(alice, bob), headers=alice.headers)
    assert r.status_code == 422


@spec
def test_transfer_moves_debt_between_groups(client, register, make_group, add_member):
    alice, bob = register("alice"), register("bob")
    trip, flat = make_group(alice, group_name="Trip"), make_group(alice, group_name="Flat", settlement_mode="simplified")
    for g in (trip, flat):
        add_member(g, bob)
    post_expense(client, alice, trip, amount="200", splits=[(alice, None), (bob, None)])
    debt = client.get(f"/api/groups/{trip['group_id']}/debts", headers=bob.headers).json()[0]

    r = client.post("/api/transfers", headers=bob.headers, json={
        "source_group_id": trip["group_id"], "target_group_id": flat["group_id"],
        "debtor_id": bob.id, "creditor_id": alice.id,
        "source": {"payer_id": bob.id, "payee_id": alice.id, "currency": "TWD", "amount": "100",
                   "repayment_date": "2026-12-03",
                   "allocations": [{"debt_id": debt["debt_id"], "paid_amount": "100", "applied_amount": "100"}]},
        "target_currency": "TWD", "target_amount": "100", "target_date": "2026-12-03",
    })
    assert r.status_code == 201
    assert client.get(f"/api/groups/{trip['group_id']}/debts", headers=bob.headers).json()[0]["status"] == "settled"


def test_my_records_across_groups(client, register, make_group, add_member):
    alice, bob = register("alice"), register("bob")
    g1, g2 = make_group(alice, group_name="A"), make_group(alice, group_name="B")
    for g in (g1, g2):
        add_member(g, bob)
        post_expense(client, alice, g, amount="100", splits=[(alice, None), (bob, None)])
    records = client.get("/api/me/records", headers=bob.headers).json()
    assert {r["group_name"] for r in records} == {"A", "B"}
    only_a = client.get("/api/me/records", params={"group_id": g1["group_id"]}, headers=bob.headers).json()
    assert {r["group_name"] for r in only_a} == {"A"}


@spec
def test_operator_suspends_user(client, register):
    op, alice = register("olivia", role="operator"), register("alice")
    r = client.patch(f"/api/admin/users/{alice.id}/status", json={"status": "suspended"}, headers=op.headers)
    assert r.status_code == 200
    assert client.post("/api/auth/login", json={"email": alice.email, "password": "password123"}).status_code == 403


@spec
def test_operator_adds_currency(client, register):
    op = register("olivia", role="operator")
    r = client.post("/api/admin/currencies", json={"code": "VND", "name": "Vietnamese Dong", "minor_unit": 0},
                    headers=op.headers)
    assert r.status_code == 201
    assert "VND" in [c["code"] for c in client.get("/api/currencies").json()]
