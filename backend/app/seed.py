"""Demo data for testing: demo users and one group they all belong to.

Created at backend startup when SEED_DEMO=true (docker-compose.yml turns it on
by default; set SEED_DEMO=false in .env to turn it off).

  demo user   DEMO_EMAIL / DEMO_PASSWORD   (default demo@splitmate.test / demo1234)
  members     alice@, bob@, carol@splitmate.test, same password
  group       DEMO_GROUP_NAME ("Demo group"), TWD, original mode, all four members
  operator    olivia@splitmate.test, same password, not in the group (for the /admin pages)

Safe to run on every start: it only creates what is missing and never changes
existing rows (a changed password stays changed; a member who left the group
stays out). To get the defaults back, reset the database (docker compose down -v).
"""

import logging

from psycopg import Connection

from .auth import hash_password
from .config import settings
from .db import pool
from .schemas import password_problem
from .services.audit import write_audit

log = logging.getLogger("uvicorn.error")

EXTRA_MEMBERS = [("alice", "alice@splitmate.test"),
                 ("bob", "bob@splitmate.test"),
                 ("carol", "carol@splitmate.test")]
OPERATOR = ("olivia", "olivia@splitmate.test")


def _get_or_create_user(conn: Connection, name: str, email: str, pw_hash: str, role: str = "user") -> int:
    row = conn.execute(
        """
        INSERT INTO users (user_name, email, password_hash, role) VALUES (%s, lower(%s), %s, %s)
        ON CONFLICT (email) DO NOTHING
        RETURNING user_id
        """,
        (name, email, pw_hash, role),
    ).fetchone()
    if row is None:  # already there
        row = conn.execute("SELECT user_id FROM users WHERE email = lower(%s)", (email,)).fetchone()
    return row["user_id"]


def seed_demo_data() -> None:
    problem = password_problem(settings.demo_password)  # same rule as registering
    if problem:
        log.warning("Demo data not created: DEMO_PASSWORD %s", problem)
        return
    try:
        pw_hash = hash_password(settings.demo_password)  # one bcrypt hash for all demo users
        with pool.connection() as conn:  # one transaction
            owner = _get_or_create_user(conn, settings.demo_user_name, settings.demo_email, pw_hash)
            members = [owner] + [_get_or_create_user(conn, n, e, pw_hash) for n, e in EXTRA_MEMBERS]
            _get_or_create_user(conn, *OPERATOR, pw_hash, role="operator")

            group = conn.execute(
                "SELECT group_id FROM groups WHERE created_by = %s AND group_name = %s",
                (owner, settings.demo_group_name),
            ).fetchone()
            if group is None:
                group = conn.execute(
                    """
                    INSERT INTO groups (group_name, base_currency, settlement_mode, created_by)
                    VALUES (%s, 'TWD', 'original', %s)
                    RETURNING group_id
                    """,
                    (settings.demo_group_name, owner),
                ).fetchone()
                write_audit(conn, actor_id=owner, entity_type="group", entity_id=group["group_id"],
                            action="create", group_id=group["group_id"], summary={"seed": "demo"})

            for uid in members:
                added = conn.execute(
                    """
                    INSERT INTO group_members (group_id, user_id) VALUES (%s, %s)
                    ON CONFLICT (group_id, user_id) DO NOTHING
                    RETURNING user_id
                    """,
                    (group["group_id"], uid),
                ).fetchone()
                if added:
                    write_audit(conn, actor_id=uid, entity_type="member", entity_id=uid,
                                action="join", group_id=group["group_id"], summary={"seed": "demo"})
        log.info("Demo data ready: log in as %s / %s (also alice@, bob@, carol@splitmate.test; "
                 "operator olivia@splitmate.test)",
                 settings.demo_email, settings.demo_password)
    except Exception as exc:  # noqa: BLE001 - demo data must never stop the API from starting
        log.warning("Demo data not created: %s", exc)
