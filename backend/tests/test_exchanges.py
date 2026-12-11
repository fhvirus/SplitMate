"""Exchanges (routers/exchanges.py): simplified mode only, move two balances in two currencies."""

from .test_balances import balances, expense


def post_exchange(client, t, by="a", **over):
    # alice (a) gives 320 TWD to bob (b), bob gives 10 USD back to alice
    body = {"user_a_id": t["a"]["user_id"], "user_b_id": t["b"]["user_id"], "from_currency": "TWD",
            "from_amount": "320", "to_currency": "USD", "to_amount": "10", "rate_source": "manual",
            "exchange_date": "2026-12-02", **over}
    return client.post(f"/api/groups/{t['group']}/exchanges", headers=t[by]["headers"], json=body)


def nonzero(b):
    return {k: v for k, v in b.items() if v != "0.00"}


def test_exchange_converts_a_debt_and_delete_undoes_it(client, trio):
    t = trio(mode="simplified")
    expense(client, t, 20, splitters="ab", currency="USD")          # bob owes alice 10 USD
    before = balances(client, t)
    r = post_exchange(client, t, by="b")
    assert r.status_code == 201, r.text
    assert r.json()["rate"] == "0.031250"
    assert nonzero(balances(client, t)) == {("a", "TWD"): "320.00", ("b", "TWD"): "-320.00"}  # now a TWD debt

    ex_id = r.json()["exchange_id"]
    assert client.delete(f"/api/exchanges/{ex_id}", headers=t["c"]["headers"]).status_code == 204
    assert nonzero(balances(client, t)) == nonzero(before) == {("a", "USD"): "10.00", ("b", "USD"): "-10.00"}
    listed = client.get(f"/api/groups/{t['group']}/exchanges", headers=t["a"]["headers"]).json()
    assert [(x["exchange_id"], x["is_deleted"]) for x in listed] == [(ex_id, True)]


def test_exchange_rejects_bad_input(client, trio, make_user):
    t = trio(mode="simplified")
    assert post_exchange(client, t, to_currency="TWD").status_code == 422                     # same currency
    assert post_exchange(client, t, user_b_id=t["a"]["user_id"]).status_code == 422           # same person
    assert post_exchange(client, t, to_currency="JPY", to_amount="10.5").status_code == 422   # JPY: 0 decimals
    stranger = make_user("dave")
    assert post_exchange(client, t, user_b_id=stranger["user_id"]).status_code == 422         # not a member (R3)
    t["d"] = stranger
    assert post_exchange(client, t, by="d").status_code == 404
