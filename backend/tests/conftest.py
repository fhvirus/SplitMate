"""Test setup.

Every run builds a FRESH database `splitmate_test` from db/*.sql (same files and
order as Docker's first start), so tests never touch your dev data and always
start from an empty, known state. The app under test is pointed at it.

Run:  docker compose exec backend pytest
"""

import os
import re
import uuid
from dataclasses import dataclass
from pathlib import Path

import psycopg
import pytest
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo
from psycopg.rows import dict_row

DB_DIR = Path(__file__).resolve().parents[2] / "db"  # /db in Docker, <repo>/db locally
INIT_FILES = ["schema.sql", "constraints.sql", "indexes.sql", "seed/reference_data.sql"]
CONSISTENCY_FILE = DB_DIR / "tests" / "consistency_test.sql"

# Must happen before anything imports app.config: the app reads these at import.
# TEST_DATABASE_URL (CI) names the test DB directly; otherwise it sits next to DATABASE_URL's.
TEST_URL = os.environ.get("TEST_DATABASE_URL") or make_conninfo(
    os.environ.get("DATABASE_URL", "postgresql://splitmate:splitmate@localhost:5432/splitmate"),
    dbname="splitmate_test")
TEST_DB = conninfo_to_dict(TEST_URL)["dbname"]
ADMIN_URL = make_conninfo(TEST_URL, dbname="postgres")  # to drop/create the test DB
os.environ["DATABASE_URL"] = TEST_URL
os.environ["SEED_DEMO"] = "false"             # tests call the seed explicitly
os.environ["ACTIVITY_LOG_ENABLED"] = "false"  # no MongoDB needed
os.environ["BCRYPT_ROUNDS"] = "4"             # fast hashing, tests only


def consistency_cases() -> list[str]:
    """Labels of the expect_ok/expect_fail cases in db/tests/consistency_test.sql, in file order."""
    text = CONSISTENCY_FILE.read_text()
    return [m.replace("''", "'") for m in re.findall(r"pg_temp\.expect_(?:ok|fail)\('((?:[^']|'')*)'", text)]


CONSISTENCY_RESULTS: list[str] = []  # one NOTICE per case: "PASS  ..." / "FAIL  ..."


@pytest.fixture(scope="session", autouse=True)
def test_database():
    try:
        admin = psycopg.connect(ADMIN_URL, autocommit=True)
    except psycopg.OperationalError as exc:
        pytest.exit(f"Can't reach Postgres for tests ({exc}).\n"
                    "Start it with:  docker compose up -d postgres   (or set TEST_DATABASE_URL)", returncode=2)
    with admin:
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

    from app.auth import Conn, CurrentUser
    from app.main import app

    @app.post("/api/_test/unbalanced-expense/{group_id}", status_code=201, include_in_schema=False)
    def _unbalanced_expense(group_id: str, user: CurrentUser, conn: Conn):
        """Test-only route: breaks a deferred rule (R1) so tests can see COMMIT failures become 422."""
        e = conn.execute(
            "INSERT INTO expenses (group_id, title, expense_date, currency, amount, split_method, created_by)"
            " VALUES (%s, 'bad', CURRENT_DATE, 'TWD', 1000, 'exact', %s) RETURNING expense_id",
            (group_id, user["user_id"]),
        ).fetchone()
        conn.execute("INSERT INTO expense_payers VALUES (%s, %s, 700)", (e["expense_id"], user["user_id"]))
        conn.execute("INSERT INTO expense_splits (expense_id, user_id, owed_amount) VALUES (%s, %s, 1000)",
                     (e["expense_id"], user["user_id"]))
        return e

    with TestClient(app) as c:  # runs startup/shutdown (opens the DB pool)
        yield c


@pytest.fixture(autouse=True)
def clean_tables(test_database):
    """Every test starts from an empty database plus the seeded reference data
    (reloaded, so a test that adds or deactivates a currency can't affect the next)."""
    with psycopg.connect(TEST_URL, autocommit=True) as conn:
        tables = [r[0] for r in conn.execute("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")]
        conn.execute(f"TRUNCATE {', '.join(tables)} RESTART IDENTITY CASCADE")
        conn.execute((DB_DIR / "seed/reference_data.sql").read_text())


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


@dataclass
class User:
    id: int
    email: str
    headers: dict


@pytest.fixture
def register(client, db):
    """register("alice", role=...) -> User(.id, .email, .headers); password "password123"."""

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
    """make_group(owner, **fields) -> the group dict. owner: a User or a make_user() dict."""

    def _make(owner, **fields) -> dict:
        headers = owner.headers if isinstance(owner, User) else owner["headers"]
        body = {"group_name": "Trip", "base_currency": "TWD", "settlement_mode": "original", **fields}
        r = client.post("/api/groups", headers=headers, json=body)
        assert r.status_code == 201, r.text
        return r.json()

    return _make


@pytest.fixture
def add_member(db):
    """add_member(group, user): straight into the DB, so tests don't depend on the join endpoint."""

    def _add(group: dict, user: User) -> None:
        db.execute("INSERT INTO group_members (group_id, user_id) VALUES (%s, %s)", (group["group_id"], user.id))

    return _add


@pytest.fixture
def trio(client, make_user, make_group):
    """alice (owner), bob and carol in one group. trio(mode=...) for another mode."""

    def _make(mode="original"):
        a, b, c = make_user("alice"), make_user("bob"), make_user("carol")
        gid = make_group(a, settlement_mode=mode)["group_id"]
        for u in (b, c):
            assert client.post(f"/api/groups/{gid}/members/me", headers=u["headers"]).status_code == 204
        return {"group": gid, "a": a, "b": b, "c": c}

    return _make
