"""Cross-group debt transfer (跨群組移轉債務)."""

from fastapi import APIRouter

from ..auth import Conn, CurrentUser
from ..deps import todo
from ..schemas import TransferIn

router = APIRouter(tags=["transfers"])


@router.post("/transfers", status_code=201)
def create_transfer(body: TransferIn, user: CurrentUser, conn: Conn):
    todo(
        "One transaction: INSERT debt_transfers; repayment in source group "
        "(debtor -> creditor, with allocations); expense in target group "
        "(creditor pays 100%, debtor owes 100%), both with transfer_id. "
        "Rule R9 checks both sides at COMMIT. write_audit in both groups."
    )
