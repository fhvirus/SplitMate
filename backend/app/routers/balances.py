"""Balances, debts and settlement suggestions (群組結算與查詢).

Balances follow decision D2 (view v_member_balances); suggestions are per
currency (decision D3). A total in the base currency comes later (D4).
"""

from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Query

from ..auth import Conn, CurrentUser
from ..deps import require_member, todo
from ..schemas import BalanceOut, GroupDebtOut, SuggestionOut
from ..services.settlement import suggest_repayments

router = APIRouter(tags=["balances"])


def _balances(conn, group_id: UUID) -> list[dict]:
    return conn.execute(
        """
        SELECT user_id, currency, balance FROM v_member_balances
        WHERE group_id = %s AND balance <> 0
        ORDER BY currency, balance DESC, user_id
        """,
        (group_id,),
    ).fetchall()


@router.get("/groups/{group_id}/balances", response_model=list[BalanceOut])
def group_balances(group_id: UUID, user: CurrentUser, conn: Conn):
    """Each member's balance per currency; members at 0 are left out."""
    require_member(conn, group_id, user["user_id"])
    return _balances(conn, group_id)


@router.get("/groups/{group_id}/debts", response_model=list[GroupDebtOut])
def group_debts(
    group_id: UUID, user: CurrentUser, conn: Conn,
    status: Literal["open", "unpaid", "partial", "settled"] | None = None,  # open = unpaid or partial
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    """Debts of non-deleted expenses (original mode, and from before a switch), newest expense first."""
    require_member(conn, group_id, user["user_id"])
    return conn.execute(
        """
        SELECT v.debt_id, v.expense_id, e.title AS expense_title, e.expense_date, v.currency,
               v.creditor_id, v.debtor_id, v.amount, v.settled, v.remaining, v.status
        FROM v_debt_status v JOIN expenses e ON e.expense_id = v.expense_id
        WHERE v.group_id = %(g)s
          AND (%(s)s::text IS NULL OR v.status = %(s)s OR (%(s)s = 'open' AND v.status <> 'settled'))
        ORDER BY e.expense_date DESC, v.debt_id DESC
        LIMIT %(limit)s OFFSET %(offset)s
        """,
        {"g": group_id, "s": status, "limit": limit, "offset": offset},
    ).fetchall()


@router.get("/groups/{group_id}/suggestions", response_model=list[SuggestionOut])
def settlement_suggestions(group_id: UUID, user: CurrentUser, conn: Conn):
    """Who should pay whom to settle up, per currency (D3).

    Original mode: one suggestion per (debtor -> creditor, currency) with what is
    still unpaid, and the debt ids (oldest first) to put in the repayment's allocations.
    Simplified mode: from the balances, the largest debtor pays the largest creditor.
    """
    group = require_member(conn, group_id, user["user_id"])
    if group["settlement_mode"] == "original":
        return conn.execute(
            """
            SELECT v.debtor_id AS payer_id, v.creditor_id AS payee_id, v.currency,
                   SUM(v.remaining) AS amount,
                   array_agg(v.debt_id ORDER BY e.expense_date, v.debt_id) AS debt_ids
            FROM v_debt_status v JOIN expenses e ON e.expense_id = v.expense_id
            WHERE v.group_id = %s AND v.remaining > 0
            GROUP BY v.debtor_id, v.creditor_id, v.currency
            ORDER BY v.currency, payee_id, payer_id
            """,
            (group_id,),
        ).fetchall()
    return [{**s, "debt_ids": []} for s in suggest_repayments(_balances(conn, group_id))]


@router.get("/me/records")
def my_records(user: CurrentUser, conn: Conn, group_id: UUID | None = None):
    todo("expenses/repayments/exchanges involving me, across groups or in one group")
