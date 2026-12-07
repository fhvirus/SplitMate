"""Groups (built part): create, list, detail, members, reference data, health."""

import uuid


def test_health(client):
    assert client.get("/api/health").json()["postgres"] == "ok"


def test_reference_data(client):
    codes = [c["code"] for c in client.get("/api/currencies").json()]
    assert {"TWD", "USD", "JPY"} <= set(codes)
    assert len(client.get("/api/categories").json()) > 0


def test_create_group(client, register, make_group):
    alice = register("alice")
    g = make_group(alice, group_name="Tokyo", base_currency="JPY")
    assert g["group_name"] == "Tokyo"
    assert g["base_currency"] == "JPY"
    assert g["settlement_mode"] == "original"
    assert g["member_count"] == 1
    assert g["mode_switched_at"] is None


def test_create_group_writes_audit_log(register, make_group, db):
    alice = register("alice")
    g = make_group(alice)
    row = db.execute("SELECT * FROM audit_logs").fetchone()
    assert (row["entity_type"], row["action"], row["actor_id"]) == ("group", "create", alice.id)
    assert row["group_id"] == uuid.UUID(g["group_id"])


def test_unknown_currency_is_422(client, register):
    alice = register("alice")
    r = client.post("/api/groups", headers=alice.headers, json={"group_name": "x", "base_currency": "XXX"})
    assert r.status_code == 422


def test_list_shows_only_my_groups(client, register, make_group):
    alice, bob = register("alice"), register("bob")
    make_group(alice, group_name="Alice's")
    make_group(bob, group_name="Bob's")
    names = [g["group_name"] for g in client.get("/api/groups", headers=alice.headers).json()]
    assert names == ["Alice's"]


def test_non_member_gets_404(client, register, make_group):
    alice, bob = register("alice"), register("bob")
    g = make_group(alice)
    assert client.get(f"/api/groups/{g['group_id']}", headers=bob.headers).status_code == 404
    assert client.get(f"/api/groups/{g['group_id']}/members", headers=bob.headers).status_code == 404


def test_members_list(client, register, make_group, add_member):
    alice, bob = register("alice"), register("bob")
    g = make_group(alice)
    add_member(g, bob)
    members = client.get(f"/api/groups/{g['group_id']}/members", headers=bob.headers).json()
    assert {m["user_name"] for m in members} == {"alice", "bob"}
    assert client.get(f"/api/groups/{g['group_id']}", headers=alice.headers).json()["member_count"] == 2


def test_bad_group_id_is_422(client, register):
    alice = register("alice")
    assert client.get("/api/groups/not-a-uuid", headers=alice.headers).status_code == 422
