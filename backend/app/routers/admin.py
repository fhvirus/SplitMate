"""Operator (業務經營者) features. Every route requires role = 'operator'."""

from fastapi import APIRouter, HTTPException, Query, status

from ..auth import Conn, Operator
from ..deps import currency_minor_unit
from ..schemas import (CategoryIn, CategoryOut, CurrencyIn, CurrencyOut, CurrencyUpdateIn, RateIn, UserOut,
                       UserStatusIn)
from ..services.audit import write_audit

router = APIRouter(prefix="/admin", tags=["admin (operator)"])


def _audit(conn, op, entity_type, entity_id, action, summary):
    write_audit(conn, actor_id=op["user_id"], entity_type=entity_type, entity_id=entity_id,
                action=action, summary=summary)


@router.get("/currencies", response_model=list[CurrencyOut])
def list_all_currencies(op: Operator, conn: Conn):
    return conn.execute("SELECT * FROM currencies ORDER BY code").fetchall()  # inactive ones too


@router.post("/currencies", response_model=CurrencyOut, status_code=201)
def add_currency(body: CurrencyIn, op: Operator, conn: Conn):
    row = conn.execute(
        "INSERT INTO currencies (code, name, minor_unit) VALUES (%s, %s, %s) RETURNING *",
        (body.code, body.name, body.minor_unit),
    ).fetchone()  # duplicate code -> UniqueViolation -> 409 (main.py)
    _audit(conn, op, "currency", body.code, "create", body.model_dump())
    return row


@router.patch("/currencies/{code}", response_model=CurrencyOut)
def update_currency(code: str, body: CurrencyUpdateIn, op: Operator, conn: Conn):
    """Rename, or deactivate / reactivate. A deactivated currency stays on old records
    but can't be chosen for new ones (deps.currency_minor_unit)."""
    row = conn.execute(
        """
        UPDATE currencies SET name = COALESCE(%s, name), is_active = COALESCE(%s, is_active)
        WHERE code = %s RETURNING *
        """,
        (body.name, body.is_active, code),
    ).fetchone()
    if not row:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Currency not found")
    _audit(conn, op, "currency", code, "update", body.model_dump(exclude_none=True))
    return row


@router.post("/rates", status_code=201)
def add_rate(body: RateIn, op: Operator, conn: Conn):
    """Add a rate, or correct the stored one for the same pair and day."""
    if body.base_code == body.quote_code:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Base and quote currencies must differ")
    for code in (body.base_code, body.quote_code):
        # Unknown -> 422 naming the code. Inactive is allowed: old records in it still need rates.
        currency_minor_unit(conn, code, old_code=code)
    row = conn.execute(
        """
        INSERT INTO exchange_rates (base_code, quote_code, rate_date, rate, source)
        VALUES (%(base_code)s, %(quote_code)s, %(rate_date)s, %(rate)s, %(source)s)
        ON CONFLICT (base_code, quote_code, rate_date) DO UPDATE SET rate = EXCLUDED.rate, source = EXCLUDED.source
        RETURNING base_code, quote_code, rate_date, rate, source
        """,
        body.model_dump(),
    ).fetchone()
    _audit(conn, op, "currency", f"{body.base_code}/{body.quote_code}", "update", body.model_dump())
    return row


@router.post("/categories", response_model=CategoryOut, status_code=201)
def add_category(body: CategoryIn, op: Operator, conn: Conn):
    row = conn.execute("INSERT INTO categories (name) VALUES (%s) RETURNING *", (body.name,)).fetchone()
    _audit(conn, op, "category", row["category_id"], "create", body.model_dump())
    return row


@router.get("/users", response_model=list[UserOut])
def list_users(
    op: Operator, conn: Conn,
    q: str | None = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    """Search by name or email (substring, case-insensitive)."""
    return conn.execute(
        """
        SELECT user_id, user_name, email, role, status FROM users
        WHERE %(q)s::text IS NULL OR user_name ILIKE '%%' || %(q)s || '%%' OR email ILIKE '%%' || %(q)s || '%%'
        ORDER BY user_id
        LIMIT %(limit)s OFFSET %(offset)s
        """,
        {"q": q, "limit": limit, "offset": offset},
    ).fetchall()


@router.patch("/users/{user_id}/status", response_model=UserOut)
def set_user_status(user_id: int, body: UserStatusIn, op: Operator, conn: Conn):
    """Suspend or reactivate. A suspended user can't log in, and their existing
    token stops working (auth.get_current_user checks the status on every request)."""
    if user_id == op["user_id"]:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "You can't change your own status")
    row = conn.execute(
        "UPDATE users SET status = %s WHERE user_id = %s AND status <> 'deleted' "
        "RETURNING user_id, user_name, email, role, status",
        (body.status, user_id),
    ).fetchone()
    if not row:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found")
    _audit(conn, op, "user", user_id, "update", {"status": body.status})
    return row


@router.get("/reports/overview")
def overview_report(op: Operator, conn: Conn):
    """Platform summary: users, groups, money volume per currency, top categories."""
    return {
        "users": conn.execute(
            "SELECT status, count(*) AS n FROM users GROUP BY status ORDER BY status").fetchall(),
        "groups": conn.execute(
            """
            SELECT g.settlement_mode, count(*) AS n,
                   count(*) FILTER (WHERE EXISTS (
                       SELECT 1 FROM expenses e WHERE e.group_id = g.group_id AND NOT e.is_deleted
                         AND e.expense_date >= CURRENT_DATE - 30)) AS active_30d
            FROM groups g GROUP BY g.settlement_mode ORDER BY g.settlement_mode
            """).fetchall(),
        "volume": conn.execute(
            """
            SELECT currency, count(*) AS expenses, sum(amount)::text AS total
            FROM expenses WHERE NOT is_deleted
            GROUP BY currency ORDER BY count(*) DESC
            """).fetchall(),
        "top_categories": conn.execute(
            """
            SELECT c.category_id, c.name, count(*) AS expenses
            FROM expenses e JOIN categories c ON c.category_id = e.category_id
            WHERE NOT e.is_deleted
            GROUP BY c.category_id, c.name ORDER BY count(*) DESC, c.category_id LIMIT 10
            """).fetchall(),
    }
