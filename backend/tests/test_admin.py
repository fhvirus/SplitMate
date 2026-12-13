"""Operator endpoints (routers/admin.py)."""

from .helpers import post_expense


def test_only_operators(client, register):
    alice = register("alice")
    assert client.get("/api/admin/users", headers=alice.headers).status_code == 403
    assert client.get("/api/admin/reports/overview", headers=alice.headers).status_code == 403


def test_suspend_cuts_existing_token_and_reactivate_restores(client, register):
    op, alice = register("olivia", role="operator"), register("alice")
    url = f"/api/admin/users/{alice.id}/status"
    assert client.patch(url, json={"status": "suspended"}, headers=op.headers).status_code == 200
    assert client.get("/api/groups", headers=alice.headers).status_code == 401
    assert client.patch(url, json={"status": "active"}, headers=op.headers).status_code == 200
    assert client.get("/api/groups", headers=alice.headers).status_code == 200
    assert client.patch(f"/api/admin/users/{op.id}/status", json={"status": "suspended"},
                        headers=op.headers).status_code == 422


def test_user_search(client, register):
    op = register("olivia", role="operator")
    register("alice"), register("bob")
    found = client.get("/api/admin/users", params={"q": "ALI"}, headers=op.headers).json()
    assert [u["user_name"] for u in found] == ["alice"]


def test_currency_lifecycle(client, register):
    op = register("olivia", role="operator")
    body = {"code": "VND", "name": "Dong", "minor_unit": 0}
    assert client.post("/api/admin/currencies", json=body, headers=op.headers).status_code == 201
    assert client.post("/api/admin/currencies", json=body, headers=op.headers).status_code == 409
    r = client.patch("/api/admin/currencies/VND", json={"is_active": False}, headers=op.headers)
    assert r.status_code == 200 and r.json()["name"] == "Dong"
    assert "VND" not in [c["code"] for c in client.get("/api/currencies").json()]
    assert client.patch("/api/admin/currencies/XXX", json={"name": "x"}, headers=op.headers).status_code == 404


def test_rate_correction_replaces_same_day(client, register, db):
    op = register("olivia", role="operator")
    rate = {"base_code": "USD", "quote_code": "TWD", "rate_date": "2026-12-01", "rate": "32"}
    assert client.post("/api/admin/rates", json=rate, headers=op.headers).status_code == 201
    assert client.post("/api/admin/rates", json={**rate, "rate": "31.5"}, headers=op.headers).status_code == 201
    rows = db.execute("SELECT rate FROM exchange_rates WHERE base_code = 'USD' AND quote_code = 'TWD'").fetchall()
    assert [str(r["rate"]) for r in rows] == ["31.50000000"]
    bad = client.post("/api/admin/rates", json={**rate, "base_code": "USX"}, headers=op.headers)
    assert bad.status_code == 422 and bad.json()["detail"] == "Unknown or inactive currency: USX"
    # A deactivated currency still gets rates: old records in it still show converted totals.
    assert client.patch("/api/admin/currencies/THB", json={"is_active": False}, headers=op.headers).status_code == 200
    assert client.post("/api/admin/rates", json={**rate, "base_code": "THB"}, headers=op.headers).status_code == 201


def test_overview_report(client, register, make_group, add_member):
    op, alice, bob = register("olivia", role="operator"), register("alice"), register("bob")
    g = make_group(alice)
    add_member(g, bob)
    post_expense(client, alice, g, amount="100", splits=[(alice, None), (bob, None)])
    r = client.get("/api/admin/reports/overview", headers=op.headers).json()
    assert r["volume"] == [{"currency": "TWD", "expenses": 1, "total": "100.00"}]
    assert {x["settlement_mode"]: x["n"] for x in r["groups"]} == {"original": 1}
