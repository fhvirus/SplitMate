"""Demo data for testing: one user and one group, created at backend startup.

Turned on with SEED_DEMO=true (docker-compose.yml does this by default; set
SEED_DEMO=false in .env to turn it off). Safe to run on every start: it only
creates what is missing and never changes existing rows, so a demo password
changed in the app stays changed. To get the defaults back, reset the
database (docker compose down -v).
"""

import logging

from .auth import hash_password
from .config import settings
from .db import pool
from .services.audit import write_audit

log = logging.getLogger("uvicorn.error")


def seed_demo_data() -> None:
    try:
        with pool.connection() as conn:  # one transaction
            user = conn.execute(
                """
                INSERT INTO users (user_name, email, password_hash)
                VALUES (%s, lower(%s), %s)
                ON CONFLICT (email) DO NOTHING
                RETURNING user_id
                """,
                (settings.demo_user_name, settings.demo_email, hash_password(settings.demo_password)),
            ).fetchone()
            if user is None:  # already there from an earlier start
                user = conn.execute(
                    "SELECT user_id FROM users WHERE email = lower(%s)", (settings.demo_email,)
                ).fetchone()
            uid = user["user_id"]

            exists = conn.execute(
                "SELECT 1 FROM groups WHERE created_by = %s AND group_name = %s",
                (uid, settings.demo_group_name),
            ).fetchone()
            if not exists:
                group = conn.execute(
                    """
                    INSERT INTO groups (group_name, base_currency, settlement_mode, created_by)
                    VALUES (%s, 'TWD', 'original', %s)
                    RETURNING group_id
                    """,
                    (settings.demo_group_name, uid),
                ).fetchone()
                conn.execute(
                    "INSERT INTO group_members (group_id, user_id) VALUES (%s, %s)",
                    (group["group_id"], uid),
                )
                write_audit(conn, actor_id=uid, entity_type="group", entity_id=group["group_id"],
                            action="create", group_id=group["group_id"], summary={"seed": "demo"})
        log.info("Demo data ready: log in as %s / %s", settings.demo_email, settings.demo_password)
    except Exception as exc:  # noqa: BLE001 - demo data must never stop the API from starting
        log.warning("Demo data not created: %s", exc)
