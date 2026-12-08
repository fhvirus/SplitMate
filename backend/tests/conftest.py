"""Test setup.

Every run builds a FRESH database `splitmate_test` from db/*.sql (same files and
order as Docker's first start), so tests never touch your dev data and always
start from an empty, known state. The app under test is pointed at it.

Run:  docker compose exec backend pytest
"""

import os
import re
import uuid
from pathlib import Path

import psycopg
import pytest
from psycopg import sql
from psycopg.conninfo import make_conninfo
from psycopg.rows import dict_row

DB_DIR = Path(__file__).resolve().parents[2] / "db"  # /db in Docker, <repo>/db locally
INIT_FILES = ["schema.sql", "constraints.sql", "indexes.sql", "seed/reference_data.sql"]
CONSISTENCY_FILE = DB_DIR / "tests" / "consistency_test.sql"
TEST_DB = "splitmate_test"

# Must happen before anything imports app.config: the app reads these at import.
ADMIN_URL = os.environ.get("DATABASE_URL", "postgresql://splitmate:splitmate@localhost:5432/splitmate")
TEST_URL = make_conninfo(ADMIN_URL, dbname=TEST_DB)
os.environ["DATABASE_URL"] = TEST_URL
os.environ["SEED_DEMO"] = "false"          # tests call the seed explicitly
os.environ["MONGO_DB"] = "splitmate_test"  # activity logs from tests go here


def consistency_cases() -> list[str]:
    """Labels of the expect_ok/expect_fail cases in db/tests/consistency_test.sql, in file order."""
    text = CONSISTENCY_FILE.read_text()
    return [m.replace("''", "'") for m in re.findall(r"pg_temp\.expect_(?:ok|fail)\('((?:[^']|'')*)'", text)]


CONSISTENCY_RESULTS: list[str] = []  # one NOTICE per case: "PASS  ..." / "FAIL  ..."


@pytest.fixture(scope="session", autouse=True)
def test_database():
    with psycopg.connect(ADMIN_URL, autocommit=True) as admin:
        admin.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(TEST_DB)))
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(TEST_DB)))
    with psycopg.connect(TEST_URL, autocommit=True) as conn:
        for name in INIT_FILES:
            conn.execute((DB_DIR / name).read_text())
        # The rule tests need a database with no users yet, so run them first.
        # The file rolls itself back, leaving the database empty again.
        conn.add_notice_handler(lambda d: CONSISTENCY_RESULTS.append(d.message_primary))
        conn.execute(CONSISTENCY_FILE.read_text())
    yield


@pytest.fixture(scope="session")
def client(test_database):
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as c:  # runs startup/shutdown (opens the DB pool)
        yield c


@pytest.fixture
def db(test_database):
    """Direct SQL access to the test database, to set up or check rows."""
    with psycopg.connect(TEST_URL, autocommit=True, row_factory=dict_row) as conn:
        yield conn


@pytest.fixture
def make_user(client):
    """make_user() -> {"token", "headers", "user_id", "email", "password"}: a new registered user."""

    def _make(name: str = "user") -> dict:
        email = f"{name}-{uuid.uuid4().hex[:8]}@test.example"
        password = "password1"
        r = client.post("/api/auth/register", json={"user_name": name, "email": email, "password": password})
        assert r.status_code == 201, r.text
        body = r.json()
        return {"token": body["access_token"], "headers": {"Authorization": f"Bearer {body['access_token']}"},
                "user_id": body["user"]["user_id"], "email": email, "password": password}

    return _make


@pytest.fixture
def make_group(client):
    def _make(owner: dict, **fields) -> str:
        r = client.post("/api/groups", headers=owner["headers"], json={"group_name": "G", **fields})
        assert r.status_code == 201, r.text
        return r.json()["group_id"]

    return _make


@pytest.fixture
def trio(client, make_user, make_group):
    """alice (owner), bob and carol in one group. trio(mode=...) for another mode."""

    def _make(mode="original"):
        a, b, c = make_user("alice"), make_user("bob"), make_user("carol")
        gid = make_group(a, settlement_mode=mode)
        for u in (b, c):
            assert client.post(f"/api/groups/{gid}/members/me", headers=u["headers"]).status_code == 204
        return {"group": gid, "a": a, "b": b, "c": c}

    return _make
