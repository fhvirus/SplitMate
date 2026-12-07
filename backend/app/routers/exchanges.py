"""Currency exchanges (匯兌), simplified-mode groups only."""

from uuid import UUID

from fastapi import APIRouter

from ..auth import Conn, CurrentUser
from ..deps import todo
from ..schemas import ExchangeIn

router = APIRouter(tags=["exchanges"])


@router.get("/groups/{group_id}/exchanges")
def list_exchanges(group_id: UUID, user: CurrentUser, conn: Conn):
    todo("exchanges of the group; rate = to_amount / from_amount")


@router.post("/groups/{group_id}/exchanges", status_code=201)
def create_exchange(group_id: UUID, body: ExchangeIn, user: CurrentUser, conn: Conn):
    todo("INSERT exchanges (trigger R5 rejects original-mode groups); market rate via services.fx; write_audit")


@router.delete("/exchanges/{exchange_id}", status_code=204)
def delete_exchange(exchange_id: int, user: CurrentUser, conn: Conn):
    todo("soft delete; write_audit")
