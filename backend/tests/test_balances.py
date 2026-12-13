"""Balances, debt list and suggestions (backend: routers/balances.py; decisions D2, D3)."""


def expense(client, t, amount, payer="a", splitters="abc", currency="TWD", date="2026-12-01"):
    r = client.post(f"/api/groups/{t['group']}/expenses", headers=t[payer]["headers"], json={
        "title": f"E{amount}", "expense_date": date, "currency": currency, "amount": str(amount),
        "split_method": "equal", "payers": [{"user_id": t[payer]["user_id"], "paid_amount": str(amount)}],
        "splits": [{"user_id": t[k]["user_id"]} for k in splitters]})
    assert r.status_code == 201, r.text
    return r.json()


def get(client, t, what, **params):
    r = client.get(f"/api/groups/{t['group']}/{what}", headers=t["a"]["headers"], params=params)
    assert r.status_code == 200, r.text
    return r.json()


def balances(client, t):
    names = {t[k]["user_id"]: k for k in "abc"}
    return {(names[b["user_id"]], b["currency"]): b["balance"] for b in get(client, t, "balances")["balances"]}


def suggestions(client, t):
    names = {t[k]["user_id"]: k for k in "abc"}
    return [(names[s["payer_id"]], names[s["payee_id"]], s["currency"], s["amount"], s["debt_ids"])
            for s in get(client, t, "suggestions")]


def test_totals_in_base_currency(client, trio, db):
    t = trio(mode="simplified")                                      # base currency TWD
    expense(client, t, 30, splitters="ab")                           # bob owes alice 15 TWD
    expense(client, t, 10, splitters="ab", currency="USD")          # and 5 USD
    totals = lambda: {u["user_id"]: u["amount_in_base"] for u in get(client, t, "balances")["totals"]}  # noqa: E731
    assert get(client, t, "balances")["base_currency"] == "TWD"
    assert totals()[t["a"]["user_id"]] is None                       # no USD rate stored yet
    db.execute("INSERT INTO exchange_rates (base_code, quote_code, rate_date, rate) VALUES "
               "('TWD', 'USD', '2026-11-30', 0.03125), ('TWD', 'USD', '2026-11-01', 0.05)")  # only the inverse pair
    body = get(client, t, "balances")
    assert totals() == {t["a"]["user_id"]: "175.00", t["b"]["user_id"]: "-175.00"}  # 15 + 5 * 32, latest rate
    assert body["rate_date"] == "2026-11-30"


def test_totals_use_cross_rates_via_eur(client, trio, db):
    """ECB publishes only EUR->X rates: TWD totals of USD balances go through EUR."""
    t = trio(mode="simplified")                                      # base currency TWD
    expense(client, t, 20, splitters="ab", currency="USD")          # bob owes alice 10 USD
    db.execute("INSERT INTO exchange_rates (base_code, quote_code, rate_date, rate) VALUES "
               "('EUR', 'TWD', '2026-11-30', 35), ('EUR', 'USD', '2026-11-30', 1.25), "
               "('EUR', 'TWD', '2026-12-01', 99)")                  # newer, but no EUR->USD that day
    body = get(client, t, "balances")
    totals = {u["user_id"]: u["amount_in_base"] for u in body["totals"]}
    assert totals == {t["a"]["user_id"]: "280.00", t["b"]["user_id"]: "-280.00"}  # 10 USD * 35 / 1.25
    assert body["rate_date"] == "2026-11-30"

    # An older direct rate doesn't win over a newer cross rate ...
    db.execute("INSERT INTO exchange_rates (base_code, quote_code, rate_date, rate) VALUES ('USD', 'TWD', '2026-11-01', 30)")
    assert get(client, t, "balances")["totals"][0]["amount_in_base"] == "280.00"
    # ... but a direct rate on the same day does (an operator's correction).
    db.execute("INSERT INTO exchange_rates (base_code, quote_code, rate_date, rate) VALUES ('USD', 'TWD', '2026-11-30', 32)")
    assert get(client, t, "balances")["totals"][0]["amount_in_base"] == "320.00"


def test_original_mode(client, trio):
    t = trio()
    e1 = expense(client, t, 300, date="2026-12-01")                  # bob, carol owe alice 100 each
    e2 = expense(client, t, 100, splitters="ab", date="2026-12-03")  # bob owes alice 50 more
    d1 = next(d["debt_id"] for d in e1["debts"] if d["debtor_id"] == t["b"]["user_id"])
    d2 = e2["debts"][0]["debt_id"]
    dc = next(d["debt_id"] for d in e1["debts"] if d["debtor_id"] == t["c"]["user_id"])
    assert balances(client, t) == {("a", "TWD"): "250.00", ("b", "TWD"): "-150.00", ("c", "TWD"): "-100.00"}
    assert suggestions(client, t) == [("b", "a", "TWD", "150.00", [d1, d2]),   # oldest debt first
                                      ("c", "a", "TWD", "100.00", [dc])]

    # bob pays his older debt with 3.12 USD (M1: it counts as the 100 TWD it settles)
    r = client.post(f"/api/groups/{t['group']}/repayments", headers=t["b"]["headers"], json={
        "payer_id": t["b"]["user_id"], "payee_id": t["a"]["user_id"], "currency": "USD", "amount": "3.12",
        "repayment_date": "2026-12-04", "allocations": [{"debt_id": d1, "paid_amount": "3.12", "applied_amount": "100"}]})
    assert r.status_code == 201, r.text
    assert balances(client, t) == {("a", "TWD"): "150.00", ("b", "TWD"): "-50.00", ("c", "TWD"): "-100.00"}
    assert suggestions(client, t) == [("b", "a", "TWD", "50.00", [d2]), ("c", "a", "TWD", "100.00", [dc])]

    debts = get(client, t, "debts")
    assert [d["debt_id"] for d in debts][0] == d2                     # newest expense first
    assert [d["debt_id"] for d in get(client, t, "debts", status="settled")] == [d1]
    assert sorted(d["debt_id"] for d in get(client, t, "debts", status="open")) == sorted([d2, dc])
    assert {d["expense_title"] for d in debts} == {"E300", "E100"}


def test_simplified_mode_per_currency(client, trio):
    t = trio("simplified")
    expense(client, t, 300)                                  # alice +200, bob -100, carol -100
    expense(client, t, 90, payer="c", splitters="bc")        # carol +45, bob -45
    expense(client, t, 1000, payer="b", splitters="ab", currency="JPY")
    assert balances(client, t) == {("a", "TWD"): "200.00", ("b", "TWD"): "-145.00", ("c", "TWD"): "-55.00",
                                   ("b", "JPY"): "500.00", ("a", "JPY"): "-500.00"}
    assert suggestions(client, t) == [("a", "b", "JPY", "500.00", []),
                                      ("b", "a", "TWD", "145.00", []), ("c", "a", "TWD", "55.00", [])]
    assert get(client, t, "debts") == []


def test_after_switch_old_debts_and_new_records_add_up(client, db, trio):
    """D2: unpaid debts from before the switch + raw amounts of records after it."""
    t = trio()
    expense(client, t, 200, splitters="ab")                  # bob owes alice 100 (a debt)
    db.execute("UPDATE groups SET settlement_mode = 'simplified' WHERE group_id = %s", (t["group"],))
    expense(client, t, 60, payer="c", splitters="bc")        # carol +30, bob -30 (no debt)
    assert balances(client, t) == {("a", "TWD"): "100.00", ("b", "TWD"): "-130.00", ("c", "TWD"): "30.00"}
    assert suggestions(client, t) == [("b", "a", "TWD", "100.00", []), ("b", "c", "TWD", "30.00", [])]


def test_settled_group_is_empty_and_bad_status_is_422(client, trio):
    t = trio()
    assert get(client, t, "balances")["balances"] == [] and get(client, t, "suggestions") == []
    r = client.get(f"/api/groups/{t['group']}/debts", headers=t["a"]["headers"], params={"status": "paid"})
    assert r.status_code == 422


def test_non_member_gets_404(client, make_user, trio):
    t = trio()
    h = make_user("outsider")["headers"]
    for what in ("balances", "debts", "suggestions"):
        assert client.get(f"/api/groups/{t['group']}/{what}", headers=h).status_code == 404


def test_my_records_across_groups(client, trio, make_group):
    t = trio()
    other = make_group(t["b"], group_name="Flat")["group_id"]                       # bob's second group, alice not in it
    e1 = expense(client, t, 300)                                       # bob owes 100: my_net -100
    expense(client, t, 50, payer="a", splitters="ac")                  # bob not in it
    e3 = client.post(f"/api/groups/{other}/expenses", headers=t["b"]["headers"], json={
        "title": "Taxi", "expense_date": "2026-12-05", "currency": "TWD", "amount": "80", "split_method": "equal",
        "payers": [{"user_id": t["b"]["user_id"], "paid_amount": "80"}],
        "splits": [{"user_id": t["b"]["user_id"]}]}).json()               # alone: my_net 0
    d = next(x["debt_id"] for x in e1["debts"] if x["debtor_id"] == t["b"]["user_id"])
    rep = client.post(f"/api/groups/{t['group']}/repayments", headers=t["b"]["headers"], json={
        "payer_id": t["b"]["user_id"], "payee_id": t["a"]["user_id"], "currency": "TWD", "amount": "40",
        "repayment_date": "2026-12-03", "allocations": [{"debt_id": d, "paid_amount": "40", "applied_amount": "40"}]}).json()

    rows = client.get("/api/me/records", headers=t["b"]["headers"]).json()
    assert [(r["type"], r["record_id"], r["group_name"], r["my_net"]) for r in rows] == [
        ("expense", e3["expense_id"], "Flat", "0.00"),
        ("repayment", rep["repayment_id"], "Trip", "40.00"),
        ("expense", e1["expense_id"], "Trip", "-100.00")]
    only = client.get("/api/me/records", headers=t["b"]["headers"], params={"group_id": other}).json()
    assert [r["record_id"] for r in only] == [e3["expense_id"]]
    alice = client.get("/api/me/records", headers=t["a"]["headers"]).json()
    assert ("repayment", "-40.00") in [(r["type"], r["my_net"]) for r in alice]   # alice was paid back
    assert client.get("/api/me/records", headers=t["a"]["headers"], params={"group_id": other}).status_code == 404
