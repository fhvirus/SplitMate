"""Groups and membership.

`create_group` is the reference example for the other routers:
  1. validate input (schemas.py)
  2. write all rows with plain SQL on `conn` (one transaction per request)
  3. write the audit log row in the same transaction
  4. return the new state
"""

from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, status

from ..auth import Conn, CurrentUser
from ..deps import currency_minor_unit, require_member
from ..schemas import AuditOut, GroupIn, GroupOut
from ..services.audit import write_audit

router = APIRouter(prefix="/groups", tags=["groups"])

GROUP_SELECT = """
    SELECT g.group_id, g.group_name, g.base_currency, g.settlement_mode,
           g.mode_switched_at, g.created_at,
           (SELECT count(*) FROM group_members m2
             WHERE m2.group_id = g.group_id AND m2.left_at IS NULL) AS member_count
    FROM groups g
"""


@router.get("", response_model=list[GroupOut])
def list_my_groups(user: CurrentUser, conn: Conn):
    return conn.execute(
        GROUP_SELECT + """
        JOIN group_members m ON m.group_id = g.group_id
        WHERE m.user_id = %s AND m.left_at IS NULL
        ORDER BY g.created_at DESC
        """,
        (user["user_id"],),
    ).fetchall()


@router.post("", response_model=GroupOut, status_code=201)
def create_group(body: GroupIn, user: CurrentUser, conn: Conn):
    currency_minor_unit(conn, body.base_currency)  # unknown or inactive -> 422
    group = conn.execute(
        """
        INSERT INTO groups (group_name, base_currency, settlement_mode, created_by)
        VALUES (%s, %s, %s, %s)
        RETURNING group_id
        """,
        (body.group_name, body.base_currency, body.settlement_mode, user["user_id"]),
    ).fetchone()
    conn.execute(
        "INSERT INTO group_members (group_id, user_id) VALUES (%s, %s)",
        (group["group_id"], user["user_id"]),
    )
    write_audit(conn, actor_id=user["user_id"], entity_type="group", entity_id=group["group_id"],
                action="create", group_id=group["group_id"], summary=body.model_dump())
    return conn.execute(GROUP_SELECT + "WHERE g.group_id = %s", (group["group_id"],)).fetchone()


@router.get("/{group_id}", response_model=GroupOut)
def get_group(group_id: UUID, user: CurrentUser, conn: Conn):
    require_member(conn, group_id, user["user_id"])
    return conn.execute(GROUP_SELECT + "WHERE g.group_id = %s", (group_id,)).fetchone()


@router.get("/{group_id}/members")
def list_members(group_id: UUID, user: CurrentUser, conn: Conn):
    require_member(conn, group_id, user["user_id"])
    return conn.execute(
        """
        SELECT u.user_id, u.user_name, m.joined_at, m.left_at
        FROM group_members m JOIN users u USING (user_id)
        WHERE m.group_id = %s
        ORDER BY m.left_at NULLS FIRST, m.joined_at
        """,
        (group_id,),
    ).fetchall()


@router.post("/{group_id}/members/me", status_code=204)
def join_group(group_id: UUID, user: CurrentUser, conn: Conn):
    """Join any group by its id; no invitation or approval (proposal 1.2.1).

    Re-joining after leaving reopens the membership: left_at is cleared and
    joined_at restarts (the earlier period stays in audit_logs).
    Joining a group you're already in changes nothing.
    """
    if not conn.execute("SELECT 1 FROM groups WHERE group_id = %s", (group_id,)).fetchone():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Group not found")
    changed = conn.execute(
        """
        INSERT INTO group_members (group_id, user_id) VALUES (%s, %s)
        ON CONFLICT (group_id, user_id) DO UPDATE
            SET joined_at = now(), left_at = NULL
            WHERE group_members.left_at IS NOT NULL
        RETURNING user_id
        """,
        (group_id, user["user_id"]),
    ).fetchone()
    if changed:  # None = already a current member
        write_audit(conn, actor_id=user["user_id"], entity_type="member", entity_id=user["user_id"],
                    action="join", group_id=group_id)


@router.delete("/{group_id}/members/me", status_code=204)
def leave_group(group_id: UUID, user: CurrentUser, conn: Conn):
    """Leave a group. Records and unsettled balances stay (proposal 1.2.1);
    a member who left can't be put on new records (rule R3, decision D5)."""
    left = conn.execute(
        """
        UPDATE group_members SET left_at = now()
        WHERE group_id = %s AND user_id = %s AND left_at IS NULL
        RETURNING user_id
        """,
        (group_id, user["user_id"]),
    ).fetchone()
    if not left:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Group not found")
    write_audit(conn, actor_id=user["user_id"], entity_type="member", entity_id=user["user_id"],
                action="leave", group_id=group_id)


@router.patch("/{group_id}/settlement-mode", response_model=GroupOut)
def switch_to_simplified(group_id: UUID, user: CurrentUser, conn: Conn):
    """Original -> simplified, one way (rule R4; the trigger sets mode_switched_at).
    Unpaid debts stay and count in the balances (decision D2). Already simplified:
    nothing changes. Waits for saves running in this group (they hold the group row FOR SHARE)."""
    require_member(conn, group_id, user["user_id"])
    if conn.execute(
        "UPDATE groups SET settlement_mode = 'simplified' WHERE group_id = %s AND settlement_mode = 'original' "
        "RETURNING group_id",
        (group_id,),
    ).fetchone():
        write_audit(conn, actor_id=user["user_id"], entity_type="group", entity_id=group_id,
                    action="switch", group_id=group_id, summary={"settlement_mode": ["original", "simplified"]})
    return conn.execute(GROUP_SELECT + "WHERE g.group_id = %s", (group_id,)).fetchone()


@router.get("/{group_id}/history", response_model=list[AuditOut])
def group_history(
    group_id: UUID, user: CurrentUser, conn: Conn,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    """Who changed what in this group, newest first (audit_logs, proposal 1.2.4)."""
    require_member(conn, group_id, user["user_id"])
    return conn.execute(
        """
        SELECT l.log_id, l.actor_id, u.user_name AS actor_name, l.entity_type, l.entity_id,
               l.action, l.summary, l.acted_at
        FROM audit_logs l JOIN users u ON u.user_id = l.actor_id
        WHERE l.group_id = %s
        ORDER BY l.acted_at DESC, l.log_id DESC
        LIMIT %s OFFSET %s
        """,
        (group_id, limit, offset),
    ).fetchall()
