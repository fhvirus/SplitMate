"""Test setup.

- Tests use their OWN database, `splitmate_test` (never your real data). It is
  created fresh at the start of every test run from db/*.sql, and every table
  except reference data is emptied before each test.
- Point it elsewhere with TEST_DATABASE_URL (default: the Docker Postgres).
- MongoDB is not needed: activity logging is switched off.

Helpers available in every test (just add them as arguments):
    client               -> FastAPI test client:  client.get("/api/...", headers=alice.headers)
    register("alice")    -> a logged-in user: .id, .headers, .email
    make_group(alice)    -> a group dict (alice is the only member)
    add_member(g, bob)   -> put bob in group g directly in the DB
    db                   -> a psycopg connection to the test DB (autocommit), for setup/checks
"""

import os
from dataclasses import dataclass
from pathlib import Path

import psycopg
import pytest
from psycopg.conninfo import conninfo_to_dict, make_conninfo
from psycopg.rows import dict_row

# ── configure the app BEFORE importing it (settings are read at import) ──
TEST_DB_URL = os.environ.get(
    "TEST_DATABASE_URL", "postgresql://splitmate:splitmate@localhost:5432/splitmate_test"
)
os.environ["DATABASE_URL"] = TEST_DB_URL
os.environ["ACTIVITY_LOG_ENABLED"] = "false"
os.environ["BCRYPT_ROUNDS"] = "4"  # fast hashing in tests only

from fastapi.testclient import TestClient  # noqa: E402

from app.auth import Conn, CurrentUser  # noqa: E402
from app.main import app  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
INIT_FILES = ["db/schema.sql", "db/constraints.sql", "db/indexes.sql", "db/seed/reference_data.sql"]
REFERENCE_TABLES = {"currencies", "categories"}  # kept between tests


# ── test-only route: proves a DB rule broken at COMMIT becomes HTTP 422 ──
@app.post("/api/_test/unbalanced-expense/{group_id}", status_code=201, include_in_schema=False)
def _unbalanced_expense(group_id: str, user: CurrentUser, conn: Conn):
    e = conn.execute(
        "INSERT INTO expenses (group_id, title, expense_date, currency, amount, split_method, created_by)"
        " VALUES (%s, 'bad', CURRENT_DATE, 'TWD', 1000, 'exact', %s) RETURNING expense_id",
        (group_id, user["user_id"]),
    ).fetchone()
    conn.execute("INSERT INTO expense_payers VALUES (%s, %s, 700)", (e["expense_id"], user["user_id"]))
    conn.execute(
        "INSERT INTO expense_splits (expense_id, user_id, owed_amount) VALUES (%s, %s, 1000)",
        (e["expense_id"], user["user_id"]),
    )
    return e


# ── database lifecycle ──
def _admin_url() -> str:
    params = conninfo_to_dict(TEST_DB_URL)
    params["dbname"] = "postgres"
    return make_conninfo(**params)


@pytest.fixture(scope="session", autouse=True)
def test_database():
    name = conninfo_to_dict(TEST_DB_URL)["dbname"]
    try:
        admin = psycopg.connect(_admin_url(), autocommit=True)
    except psycopg.OperationalError as exc:
        pytest.exit(
            f"Can't reach Postgres for tests ({exc}).\n"
            "Start it with:  docker compose up -d postgres\n"
            "or set TEST_DATABASE_URL to a server you can create databases on.",
            returncode=2,
        )
    with admin:
        admin.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
        admin.execute(f'CREATE DATABASE "{name}"')
    with psycopg.connect(TEST_DB_URL, autocommit=True) as conn:
        for f in INIT_FILES:
            conn.execute((REPO / f).read_text())
    yield


@pytest.fixture(scope="session")
def client(test_database):
    with TestClient(app) as c:  # runs startup/shutdown (opens the pool)
        yield c


@pytest.fixture
def db():
    with psycopg.connect(TEST_DB_URL, autocommit=True, row_factory=dict_row) as conn:
        yield conn


@pytest.fixture(autouse=True)
def clean_tables(test_database):
    with psycopg.connect(TEST_DB_URL, autocommit=True) as conn:
        tables = [
            r[0]
            for r in conn.execute("SELECT tablename FROM pg_tables WHERE schemaname = 'public'").fetchall()
            if r[0] not in REFERENCE_TABLES
        ]
        conn.execute(f"TRUNCATE {', '.join(tables)} RESTART IDENTITY CASCADE")


# ── helpers ──
@dataclass
class User:
    id: int
    email: str
    headers: dict


@pytest.fixture
def register(client, db):
    def _register(name: str, role: str = "user") -> User:
        email = f"{name}@test.com"
        r = client.post("/api/auth/register", json={"user_name": name, "email": email, "password": "password123"})
        assert r.status_code == 201, r.text
        body = r.json()
        if role != "user":
            db.execute("UPDATE users SET role = %s WHERE user_id = %s", (role, body["user"]["user_id"]))
        return User(body["user"]["user_id"], email, {"Authorization": f"Bearer {body['access_token']}"})

    return _register


@pytest.fixture
def make_group(client):
    def _make_group(owner: User, **fields) -> dict:
        body = {"group_name": "Trip", "base_currency": "TWD", "settlement_mode": "original", **fields}
        r = client.post("/api/groups", json=body, headers=owner.headers)
        assert r.status_code == 201, r.text
        return r.json()

    return _make_group


@pytest.fixture
def add_member(db):
    """Add a member directly in the DB, so tests don't depend on the join endpoint."""
    def _add_member(group: dict, user: User) -> None:
        db.execute("INSERT INTO group_members (group_id, user_id) VALUES (%s, %s)", (group["group_id"], user.id))

    return _add_member

