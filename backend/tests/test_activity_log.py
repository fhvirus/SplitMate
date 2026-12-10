"""MongoDB activity log (backend: logging_mw.py), the NoSQL part.

No Mongo needed: the collection is replaced by a fake that records inserts.
"""

from types import SimpleNamespace

from app import logging_mw


def fake_mongo(monkeypatch, insert_one):
    monkeypatch.setattr(logging_mw.settings, "activity_log_enabled", True)
    monkeypatch.setattr(logging_mw, "_paused_until", 0.0)
    monkeypatch.setattr(logging_mw, "mongo_db", SimpleNamespace(activity_logs=SimpleNamespace(insert_one=insert_one)))


def test_one_document_per_api_request(client, monkeypatch, make_user, make_group):
    u = make_user()
    gid = make_group(u)["group_id"]
    docs = []
    fake_mongo(monkeypatch, docs.append)

    assert client.get(f"/api/groups/{gid}?x=1", headers=u["headers"]).status_code == 200
    client.get("/docs")  # not under /api/: not logged

    assert len(docs) == 1
    d = docs[0]
    assert (d["user_id"], d["method"], d["path"], d["route"], d["query"], d["status"]) == (
        u["user_id"], "GET", f"/api/groups/{gid}", "/api/groups/{group_id}", {"x": "1"}, 200)
    assert d["duration_ms"] >= 0 and d["at"].tzinfo is not None


def test_mongo_error_pauses_logging_but_not_the_request(client, monkeypatch, make_user):
    u = make_user()
    calls = []

    def broken(doc):
        calls.append(doc)
        raise RuntimeError("mongo down")

    fake_mongo(monkeypatch, broken)
    assert client.get("/api/auth/me", headers=u["headers"]).status_code == 200  # request still works
    assert client.get("/api/auth/me", headers=u["headers"]).status_code == 200
    assert len(calls) == 1  # second request skipped: logging paused for 30 s
