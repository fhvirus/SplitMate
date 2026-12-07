"""Repayments (還款)."""

from uuid import UUID

from fastapi import APIRouter

from ..auth import Conn, CurrentUser
from ..deps import todo
from ..schemas import RepaymentIn, RepaymentUpdateIn

router = APIRouter(tags=["repayments"])


@router.get("/groups/{group_id}/repayments")
def list_repayments(group_id: UUID, user: CurrentUser, conn: Conn):
    todo("repayments of the group with their allocations")


@router.post("/groups/{group_id}/repayments", status_code=201)
def create_repayment(group_id: UUID, body: RepaymentIn, user: CurrentUser, conn: Conn):
    todo(
        "INSERT repayments + repayment_allocations (original mode). "
        "Trigger R6 locks each debt row (SELECT ... FOR UPDATE), so two clients "
        "repaying the same debt can't over-pay it. write_audit."
    )


@router.put("/repayments/{repayment_id}")
def update_repayment(repayment_id: int, body: RepaymentUpdateIn, user: CurrentUser, conn: Conn):
    todo("optimistic lock on version (409 on conflict), replace allocations, write_audit")


@router.delete("/repayments/{repayment_id}", status_code=204)
def delete_repayment(repayment_id: int, user: CurrentUser, conn: Conn):
    todo("soft delete; its allocations stop counting in v_debt_status; write_audit")
