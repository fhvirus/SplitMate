"""SPEC: groups (unbuilt part). Owner: package C.

Contract:
  POST   /api/groups/{id}/members/me        -> 204   anyone can join, no approval
  DELETE /api/groups/{id}/members/me        -> 204   sets left_at; records stay
  PATCH  /api/groups/{id}/settlement-mode   -> 200   GroupOut, mode 'simplified'
  GET    /api/groups/{id}/history           -> 200   [{entity_type, entity_id, action, actor_id, actor_name, acted_at, summary}]
"""

from .markers import spec


@spec
def test_join_group(client, register, make_group):
    alice, bob = register("alice"), register("bob")
    g = make_group(alice)
    assert client.post(f"/api/groups/{g['group_id']}/members/me", headers=bob.headers).status_code == 204
    assert client.get(f"/api/groups/{g['group_id']}", headers=bob.headers).json()["member_count"] == 2


@spec
def test_leave_group_keeps_member_in_history(client, register, make_group, add_member):
    alice, bob = register("alice"), register("bob")
    g = make_group(alice)
    add_member(g, bob)
    assert client.delete(f"/api/groups/{g['group_id']}/members/me", headers=bob.headers).status_code == 204
    assert client.get(f"/api/groups/{g['group_id']}", headers=bob.headers).status_code == 404
    members = client.get(f"/api/groups/{g['group_id']}/members", headers=alice.headers).json()
    assert [m["left_at"] is not None for m in members if m["user_id"] == bob.id] == [True]


@spec
def test_switch_to_simplified(client, register, make_group):
    alice = register("alice")
    g = make_group(alice)
    r = client.patch(f"/api/groups/{g['group_id']}/settlement-mode", headers=alice.headers)
    assert r.status_code == 200
    assert r.json()["settlement_mode"] == "simplified"
    assert r.json()["mode_switched_at"] is not None


@spec
def test_history_lists_changes_newest_first(client, register, make_group, add_member):
    alice, bob = register("alice"), register("bob")
    g = make_group(alice)
    add_member(g, bob)
    client.patch(f"/api/groups/{g['group_id']}/settlement-mode", headers=alice.headers)
    history = client.get(f"/api/groups/{g['group_id']}/history", headers=bob.headers).json()
    assert [h["action"] for h in history][:2] == ["switch", "create"]
    assert history[0]["actor_name"] == "alice"
