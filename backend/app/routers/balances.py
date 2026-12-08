"""Balances, debts and settlement suggestions (群組結算與查詢).

Balances follow decision D2 (view v_member_balances); suggestions are per
currency (decision D3). Totals in the group's base currency use the latest
stored rate (services/fx.py).
"""

from decimal import Decimal
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Query

from ..auth import Conn, CurrentUser
from ..deps import require_member
from ..schemas import GroupBalancesOut, GroupDebtOut, RecordOut, SuggestionOut
from ..services.fx import latest_rate
from ..services.settlement import quantum, suggest_repayments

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


@router.get("/groups/{group_id}/balances", response_model=GroupBalancesOut)
def group_balances(group_id: UUID, user: CurrentUser, conn: Conn):
    """Each member's balance per currency (members at 0 left out), plus one
    total per member in the base currency. A total is null when a currency
    has no stored rate; rate_date is the oldest rate used."""
    base = require_member(conn, group_id, user["user_id"])["base_currency"]
    rows = _balances(conn, group_id)
    rates = {c: latest_rate(conn, c, base) for c in {r["currency"] for r in rows}}
    totals: dict[int, Decimal | None] = {}
    for r in rows:
        rate, total = rates[r["currency"]], totals.get(r["user_id"], Decimal(0))
        totals[r["user_id"]] = None if rate is None or total is None else total + r["balance"] * rate["rate"]
    q = quantum(conn.execute("SELECT minor_unit FROM currencies WHERE code = %s", (base,)).fetchone()["minor_unit"])
    # Rounded per member, so converted totals may miss 0 by a cent or two.
    return {
        "base_currency": base,
        "balances": rows,
        "totals": [{"user_id": u, "amount_in_base": t if t is None else t.quantize(q)} for u, t in totals.items()],
        "rate_date": min((r["rate_date"] for c, r in rates.items() if r and c != base), default=None),
    }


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


@router.get("/me/records", response_model=list[RecordOut])
def my_records(
    user: CurrentUser, conn: Conn,
    group_id: UUID | None = None,   # None = all my groups
    include_deleted: bool = True,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    """Expenses, repayments and exchanges I'm part of, in the groups I'm a current
    member of (or only `group_id`), newest first (proposal 1.2.3)."""
    if group_id is not None:
        require_member(conn, group_id, user["user_id"])
    return conn.execute(
        """
        WITH my_groups AS (
            SELECT m.group_id, g.group_name FROM group_members m JOIN groups g USING (group_id)
            WHERE m.user_id = %(u)s AND m.left_at IS NULL AND (%(g)s::uuid IS NULL OR m.group_id = %(g)s)
        )
        SELECT * FROM (
            SELECT 'expense' AS type, e.expense_id AS record_id, e.group_id, mg.group_name,
                   e.expense_date AS record_date, e.title, e.currency, e.amount, e.is_deleted,
                   COALESCE((SELECT paid_amount FROM expense_payers p WHERE p.expense_id = e.expense_id AND p.user_id = %(u)s), 0)
                 - COALESCE((SELECT owed_amount FROM expense_splits s WHERE s.expense_id = e.expense_id AND s.user_id = %(u)s), 0)
                   AS my_net
            FROM expenses e JOIN my_groups mg USING (group_id)
            WHERE e.expense_id IN (SELECT expense_id FROM expense_payers WHERE user_id = %(u)s
                                   UNION SELECT expense_id FROM expense_splits WHERE user_id = %(u)s)
            UNION ALL
            SELECT 'repayment', r.repayment_id, r.group_id, mg.group_name, r.repayment_date, NULL,
                   r.currency, r.amount, r.is_deleted,
                   CASE WHEN r.payer_id = %(u)s THEN r.amount ELSE -r.amount END
            FROM repayments r JOIN my_groups mg USING (group_id)
            WHERE %(u)s IN (r.payer_id, r.payee_id)
            UNION ALL
            SELECT 'exchange', x.exchange_id, x.group_id, mg.group_name, x.exchange_date, NULL,
                   x.from_currency, x.from_amount, x.is_deleted, NULL
            FROM exchanges x JOIN my_groups mg USING (group_id)
            WHERE %(u)s IN (x.user_a_id, x.user_b_id)
        ) rec
        WHERE %(d)s OR NOT rec.is_deleted
        ORDER BY record_date DESC, type, record_id DESC
        LIMIT %(limit)s OFFSET %(offset)s
        """,
        {"u": user["user_id"], "g": group_id, "d": include_deleted, "limit": limit, "offset": offset},
    ).fetchall()
