"""Operator (業務經營者) features. Every route requires role = 'operator'."""

from fastapi import APIRouter

from ..auth import Conn, Operator
from ..deps import todo
from ..schemas import RateIn, UserStatusIn

router = APIRouter(prefix="/admin", tags=["admin (operator)"])


@router.post("/currencies", status_code=201)
def add_currency(op: Operator, conn: Conn):
    todo("INSERT currencies; write_audit")


@router.patch("/currencies/{code}")
def update_currency(code: str, op: Operator, conn: Conn):
    todo("rename / activate / deactivate a currency")


@router.post("/rates", status_code=201)
def add_rate(body: RateIn, op: Operator, conn: Conn):
    todo("INSERT exchange_rates (manual correction of market data)")


@router.post("/categories", status_code=201)
def add_category(op: Operator, conn: Conn):
    todo("INSERT categories")


@router.get("/users")
def list_users(op: Operator, conn: Conn, q: str | None = None):
    todo("search users by name/email, paginated")


@router.patch("/users/{user_id}/status")
def set_user_status(user_id: int, body: UserStatusIn, op: Operator, conn: Conn):
    todo("suspend / reactivate; write_audit")


@router.get("/reports/overview")
def overview_report(op: Operator, conn: Conn):
    todo("active groups, volume per currency, top categories (joins over large tables)")
