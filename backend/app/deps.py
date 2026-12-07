"""Shared helpers for routers."""

from typing import NoReturn
from uuid import UUID

from fastapi import HTTPException, status
from psycopg import Connection


def todo(what: str) -> NoReturn:
    """Placeholder for endpoints that are not implemented yet (HTTP 501)."""
    raise HTTPException(status.HTTP_501_NOT_IMPLEMENTED, f"TODO: {what}")


def require_member(conn: Connection, group_id: UUID, user_id: int) -> dict:
    """Return the group row if `user_id` is a current member, else 404.

    404 (not 403) so non-members can't probe which group ids exist.
    """
    group = conn.execute(
        """
        SELECT g.* FROM groups g
        JOIN group_members m ON m.group_id = g.group_id
        WHERE g.group_id = %s AND m.user_id = %s AND m.left_at IS NULL
        """,
        (group_id, user_id),
    ).fetchone()
    if not group:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Group not found")
    return group
