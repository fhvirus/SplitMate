"""Balances, debts and settlement suggestions (群組結算與查詢)."""

from uuid import UUID

from fastapi import APIRouter

from ..auth import Conn, CurrentUser
from ..deps import todo

router = APIRouter(tags=["balances"])


@router.get("/groups/{group_id}/balances")
def group_balances(group_id: UUID, user: CurrentUser, conn: Conn):
    todo(
        "v_member_balances per member per currency, plus a total in the group's "
        "base currency using services.fx.latest_rate (show the rate date)"
    )


@router.get("/groups/{group_id}/debts")
def group_debts(group_id: UUID, user: CurrentUser, conn: Conn, status: str | None = None):
    todo("original mode: rows of v_debt_status (unpaid / partial / settled)")


@router.get("/groups/{group_id}/suggestions")
def settlement_suggestions(group_id: UUID, user: CurrentUser, conn: Conn):
    todo("services.settlement.suggest_repayments")


@router.get("/me/records")
def my_records(user: CurrentUser, conn: Conn, group_id: UUID | None = None):
    todo("expenses/repayments/exchanges involving me, across groups or in one group")
