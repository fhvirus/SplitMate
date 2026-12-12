"""Currency exchanges (匯兌), simplified-mode groups only.

user_a gives from_amount (from_currency) to user_b; user_b gives to_amount
(to_currency) back. The DB checks the mode and membership (R5, R3, trigger
exchange_checks, which locks the mode with group_mode) and a <> b, from <> to.
"""

from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, status

from ..auth import Conn, CurrentUser
from ..deps import currency_minor_unit, require_member
from ..schemas import ExchangeIn, ExchangeOut
from ..services.audit import write_audit
from ..services.settlement import check_precision

router = APIRouter(tags=["exchanges"])

EXCHANGE_SELECT = """
    SELECT exchange_id, group_id, user_a_id, user_b_id, from_currency, from_amount, to_currency, to_amount,
           ROUND(to_amount / from_amount, 6) AS rate, rate_source, exchange_date,
           created_by, created_at, version, is_deleted
    FROM exchanges
"""


@router.get("/groups/{group_id}/exchanges", response_model=list[ExchangeOut])
def list_exchanges(
    group_id: UUID, user: CurrentUser, conn: Conn,
    include_deleted: bool = True,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    require_member(conn, group_id, user["user_id"])
    return conn.execute(
        EXCHANGE_SELECT + """
        WHERE group_id = %s AND (%s OR NOT is_deleted)
        ORDER BY exchange_date DESC, exchange_id DESC
        LIMIT %s OFFSET %s
        """,
        (group_id, include_deleted, limit, offset),
    ).fetchall()


@router.post("/groups/{group_id}/exchanges", response_model=ExchangeOut, status_code=201)
def create_exchange(group_id: UUID, body: ExchangeIn, user: CurrentUser, conn: Conn):
    require_member(conn, group_id, user["user_id"])
    if body.user_a_id == body.user_b_id:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "An exchange needs two different people")
    if body.from_currency == body.to_currency:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "An exchange needs two different currencies")
    check_precision(body.from_amount, currency_minor_unit(conn, body.from_currency), "from amount")
    check_precision(body.to_amount, currency_minor_unit(conn, body.to_currency), "to amount")
    exchange_id = conn.execute(
        """
        INSERT INTO exchanges (group_id, user_a_id, user_b_id, from_currency, from_amount, to_currency, to_amount,
                               rate_source, exchange_date, created_by)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        RETURNING exchange_id
        """,
        (group_id, body.user_a_id, body.user_b_id, body.from_currency, body.from_amount, body.to_currency,
         body.to_amount, body.rate_source, body.exchange_date, user["user_id"]),
    ).fetchone()["exchange_id"]
    write_audit(conn, actor_id=user["user_id"], entity_type="exchange", entity_id=exchange_id,
                action="create", group_id=group_id, summary=body.model_dump())
    conn.execute("SET CONSTRAINTS ALL IMMEDIATE")
    return conn.execute(EXCHANGE_SELECT + "WHERE exchange_id = %s", (exchange_id,)).fetchone()


@router.delete("/exchanges/{exchange_id}", status_code=204)
def delete_exchange(exchange_id: int, user: CurrentUser, conn: Conn):
    old = conn.execute(
        """
        SELECT x.* FROM exchanges x
        JOIN group_members m ON m.group_id = x.group_id AND m.user_id = %s AND m.left_at IS NULL
        WHERE x.exchange_id = %s
        FOR UPDATE OF x
        """,
        (user["user_id"], exchange_id),
    ).fetchone()
    if not old:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Exchange not found")
    if old["is_deleted"]:
        return
    conn.execute("UPDATE exchanges SET is_deleted = TRUE WHERE exchange_id = %s", (exchange_id,))
    write_audit(conn, actor_id=user["user_id"], entity_type="exchange", entity_id=exchange_id,
                action="delete", group_id=old["group_id"],
                summary={"user_a_id": old["user_a_id"], "user_b_id": old["user_b_id"],
                         "from": f"{old['from_amount']} {old['from_currency']}",
                         "to": f"{old['to_amount']} {old['to_currency']}"})
