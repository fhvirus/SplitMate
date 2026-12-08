"""Change history (異動歷程). Call inside the same transaction as the change."""

import json
from functools import partial

from psycopg import Connection
from psycopg.types.json import Jsonb

# Dates and Decimal amounts aren't plain JSON: store them as strings.
_dumps = partial(json.dumps, default=str)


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
         Jsonb(summary, dumps=_dumps) if summary is not None else None),
    )
