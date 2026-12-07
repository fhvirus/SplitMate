"""Change history (異動歷程). Call inside the same transaction as the change."""

from psycopg import Connection
from psycopg.types.json import Jsonb


def write_audit(
    conn: Connection,
    *,
    actor_id: int,
    entity_type: str,
    entity_id: object,
    action: str,
    group_id: object | None = None,
    summary: dict | None = None,
) -> None:
    conn.execute(
        """
        INSERT INTO audit_logs (group_id, actor_id, entity_type, entity_id, action, summary)
        VALUES (%s, %s, %s, %s, %s, %s)
        """,
        (group_id, actor_id, entity_type, str(entity_id), action,
         Jsonb(summary) if summary is not None else None),
    )
