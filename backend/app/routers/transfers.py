"""Cross-group debt transfer (跨群組移轉債務).

One transaction: the debtor repays the creditor in the source group, and the
same debt reappears in the target group as an expense the creditor paid and
the debtor owes in full. Rule R9 checks both halves at COMMIT; members must be
current in both groups (R3).
"""

from fastapi import APIRouter, HTTPException, status

from ..auth import Conn, CurrentUser
from ..schemas import ExpenseIn, PayerIn, SplitIn, TransferIn
from .expenses import insert_expense
from .repayments import insert_repayment

router = APIRouter(tags=["transfers"])


@router.post("/transfers", status_code=201)
def create_transfer(body: TransferIn, user: CurrentUser, conn: Conn):
    if (body.source.payer_id, body.source.payee_id) != (body.debtor_id, body.creditor_id):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                            "The source repayment must go from the debtor to the creditor")
    if body.source_group_id == body.target_group_id:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Source and target groups must differ")
    transfer_id = conn.execute(
        """
        INSERT INTO debt_transfers (source_group_id, target_group_id, debtor_id, creditor_id, created_by)
        VALUES (%s, %s, %s, %s, %s)
        RETURNING transfer_id
        """,
        (body.source_group_id, body.target_group_id, body.debtor_id, body.creditor_id, user["user_id"]),
    ).fetchone()["transfer_id"]
    expense_id = insert_expense(conn, body.target_group_id, ExpenseIn(
        title=body.target_title, expense_date=body.target_date, currency=body.target_currency,
        amount=body.target_amount, split_method="exact",
        payers=[PayerIn(user_id=body.creditor_id, paid_amount=body.target_amount)],
        splits=[SplitIn(user_id=body.debtor_id, owed_amount=body.target_amount)],
    ), user["user_id"], transfer_id)
    # Repayment last: insert_repayment runs the deferred checks, so R9 must see both halves by then.
    repayment_id = insert_repayment(conn, body.source_group_id, body.source, user["user_id"], transfer_id)
    conn.execute("SET CONSTRAINTS ALL IMMEDIATE")  # R9 now, so its error is a 422 for this request
    return {"transfer_id": transfer_id, "repayment_id": repayment_id, "expense_id": expense_id}
