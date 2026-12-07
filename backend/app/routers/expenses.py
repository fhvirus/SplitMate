"""Expenses (支出)."""

from uuid import UUID

from fastapi import APIRouter

from ..auth import Conn, CurrentUser
from ..deps import todo
from ..schemas import ExpenseIn, ExpenseUpdateIn

router = APIRouter(tags=["expenses"])


@router.get("/groups/{group_id}/expenses")
def list_expenses(group_id: UUID, user: CurrentUser, conn: Conn, include_deleted: bool = True):
    todo("expenses of the group with payers/splits; deleted ones flagged for 「已刪除」 style")


@router.post("/groups/{group_id}/expenses", status_code=201)
def create_expense(group_id: UUID, body: ExpenseIn, user: CurrentUser, conn: Conn):
    todo(
        "compute_splits -> INSERT expenses, expense_payers, expense_splits; "
        "original mode: generate_debts -> INSERT debt_items; write_audit. "
        "Rules R1-R3 are checked at COMMIT."
    )


@router.get("/expenses/{expense_id}")
def get_expense(expense_id: int, user: CurrentUser, conn: Conn):
    todo("one expense with payers, splits, debts")


@router.put("/expenses/{expense_id}")
def update_expense(expense_id: int, body: ExpenseUpdateIn, user: CurrentUser, conn: Conn):
    todo(
        "UPDATE expenses ... WHERE expense_id = %s AND version = %s; "
        "0 rows -> HTTP 409 (someone else edited it). Then replace payers/splits/debts; write_audit."
    )


@router.delete("/expenses/{expense_id}", status_code=204)
def delete_expense(expense_id: int, user: CurrentUser, conn: Conn):
    todo("soft delete: is_deleted = TRUE (trigger R8 blocks it if repayments exist); write_audit")
