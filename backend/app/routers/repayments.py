"""Repayments (還款): create, list, view, edit, soft delete.

Rules (full list with tests: docs/rules.md):
  * Original mode: a repayment settles one or more debts, wholly or partly
    (allocations). Paid amounts (repayment currency) add up to the repayment;
    applied amounts are in each debt's currency. Same currency -> paid = applied.
    The DB checks again: right people, same group, no over-payment under
    concurrency (R6), fully allocated (R7).
  * Simplified mode: no allocations; the payment just moves the two balances.
  * Edit = optimistic locking (version -> 409). Date and notes can always
    change; people/amounts can't on a transfer's repayment or on one from
    before the switch to simplified mode (its allocations can't be rebuilt, R5).
  * Delete is soft. A transfer's repayment is deleted with the transfer (R9).
"""

from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, status
from psycopg import Connection

from ..auth import Conn, CurrentUser
from ..deps import require_member
from ..schemas import RepaymentIn, RepaymentOut, RepaymentUpdateIn
from ..services.audit import write_audit
from ..services.settlement import check_precision

router = APIRouter(tags=["repayments"])

REPAYMENT_SELECT = """
    SELECT repayment_id, group_id, payer_id, payee_id, currency, amount, repayment_date, notes,
           transfer_id, created_by, created_at, updated_at, version, is_deleted
    FROM repayments
"""


def _attach_allocations(conn: Connection, rows: list[dict]) -> list[dict]:
    ids = [r["repayment_id"] for r in rows]
    by_id = {r["repayment_id"]: {**r, "allocations": []} for r in rows}
    for a in conn.execute(
        """
        SELECT a.repayment_id, a.debt_id, d.expense_id, e.title AS expense_title, e.currency AS debt_currency,
               a.paid_amount, a.applied_amount
        FROM repayment_allocations a
        JOIN debt_items d ON d.debt_id = a.debt_id
        JOIN expenses e ON e.expense_id = d.expense_id
        WHERE a.repayment_id = ANY(%s)
        ORDER BY a.debt_id
        """,
        (ids,),
    ):
        by_id[a.pop("repayment_id")]["allocations"].append(a)
    return [by_id[i] for i in ids]


def _detail(conn: Connection, repayment_id: int) -> dict:
    row = conn.execute(REPAYMENT_SELECT + "WHERE repayment_id = %s", (repayment_id,)).fetchone()
    return _attach_allocations(conn, [row])[0]


def _load_for_write(conn: Connection, repayment_id: int, user_id: int) -> dict:
    """The repayment row, locked until COMMIT, if the user is a current member of its group."""
    row = conn.execute(
        """
        SELECT r.*, g.settlement_mode,
               EXISTS (SELECT 1 FROM repayment_allocations a WHERE a.repayment_id = r.repayment_id) AS has_allocations
        FROM repayments r
        JOIN groups g ON g.group_id = r.group_id
        JOIN group_members m ON m.group_id = r.group_id AND m.user_id = %s AND m.left_at IS NULL
        WHERE r.repayment_id = %s
        FOR UPDATE OF r
        """,
        (user_id, repayment_id),
    ).fetchone()
    if not row:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Repayment not found")
    return row


def _bad(message: str):
    raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, message)


def _check(conn: Connection, group: dict, body: RepaymentIn, old: dict | None) -> list[dict]:
    """Validate a repayment for `group`. Returns the allocations, sorted by debt_id
    (a fixed order, so two repayments lock their debts in the same order)."""
    if body.payer_id == body.payee_id:
        _bad("Payer and payee must be different people")
    cur = conn.execute("SELECT minor_unit, is_active FROM currencies WHERE code = %s", (body.currency,)).fetchone()
    if not cur or (not cur["is_active"] and (old is None or old["currency"] != body.currency)):
        _bad(f"Unknown or inactive currency: {body.currency}")
    check_precision(body.amount, cur["minor_unit"], "amount")  # SplitError -> 422 (main.py)

    allocations = sorted((a.model_dump() for a in body.allocations), key=lambda a: a["debt_id"])
    if group["settlement_mode"] == "simplified":
        if allocations:
            _bad("Simplified-mode groups don't settle individual debts: send no allocations")
        return []

    if not allocations:
        _bad("In original mode, say which debts this repayment settles (allocations)")
    ids = [a["debt_id"] for a in allocations]
    if len(set(ids)) != len(ids):
        _bad("Each debt can appear only once in a repayment")
    total = sum(a["paid_amount"] for a in allocations)
    if total != body.amount:
        _bad(f"Allocations pay {total} in total, but the repayment is {body.amount}")

    debts = {d["debt_id"]: d for d in conn.execute(
        """
        SELECT v.debt_id, v.creditor_id, v.debtor_id, v.currency, c.minor_unit
        FROM v_debt_status v JOIN currencies c ON c.code = v.currency
        WHERE v.group_id = %s AND v.debt_id = ANY(%s)
        """,
        (group["group_id"], ids),
    )}
    for a in allocations:
        d = debts.get(a["debt_id"])
        if d is None:
            _bad(f"Debt {a['debt_id']} is not a debt of this group (or its expense was deleted)")
        if (d["debtor_id"], d["creditor_id"]) != (body.payer_id, body.payee_id):
            _bad(f"Debt {a['debt_id']} is owed by user {d['debtor_id']} to user {d['creditor_id']}, "
                 f"not by {body.payer_id} to {body.payee_id}")
        check_precision(a["paid_amount"], cur["minor_unit"], "paid amount")
        check_precision(a["applied_amount"], d["minor_unit"], "applied amount")
        if d["currency"] == body.currency and a["paid_amount"] != a["applied_amount"]:
            _bad(f"Debt {a['debt_id']} is in {body.currency} too, so paid and applied amounts must be equal")
    return allocations


def _write_allocations(conn: Connection, repayment_id: int, allocations: list[dict]) -> None:
    if allocations:
        conn.cursor().executemany(
            "INSERT INTO repayment_allocations (repayment_id, debt_id, paid_amount, applied_amount) VALUES (%s, %s, %s, %s)",
            [(repayment_id, a["debt_id"], a["paid_amount"], a["applied_amount"]) for a in allocations],
        )


@router.get("/groups/{group_id}/repayments", response_model=list[RepaymentOut])
def list_repayments(
    group_id: UUID, user: CurrentUser, conn: Conn,
    include_deleted: bool = True,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    require_member(conn, group_id, user["user_id"])
    rows = conn.execute(
        REPAYMENT_SELECT + """
        WHERE group_id = %s AND (%s OR NOT is_deleted)
        ORDER BY repayment_date DESC, repayment_id DESC
        LIMIT %s OFFSET %s
        """,
        (group_id, include_deleted, limit, offset),
    ).fetchall()
    return _attach_allocations(conn, rows)


def insert_repayment(conn: Connection, group_id: UUID, body: RepaymentIn, actor_id: int,
                     transfer_id: UUID | None = None) -> int:
    """Check and save one repayment with its allocations; return its id.

    Shared with the debt-transfer endpoint (the source-group half of a transfer).
    Raises HTTPException (404 not a member, 422 bad input); DB rules raise at the latest at the end.
    """
    group = require_member(conn, group_id, actor_id)
    # Read the mode with a lock (group_mode, FOR SHARE): a concurrent switch to
    # simplified waits for this save, or this save sees the new mode.
    group["settlement_mode"] = conn.execute("SELECT group_mode(%s) AS m", (group_id,)).fetchone()["m"]
    allocations = _check(conn, group, body, None)
    repayment_id = conn.execute(
        """
        INSERT INTO repayments (group_id, payer_id, payee_id, currency, amount, repayment_date, notes,
                                created_by, transfer_id)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
        RETURNING repayment_id
        """,
        (group_id, body.payer_id, body.payee_id, body.currency, body.amount, body.repayment_date,
         body.notes, actor_id, transfer_id),
    ).fetchone()["repayment_id"]
    _write_allocations(conn, repayment_id, allocations)
    write_audit(conn, actor_id=actor_id, entity_type="repayment", entity_id=repayment_id,
                action="create", group_id=group_id, summary=body.model_dump())
    conn.execute("SET CONSTRAINTS ALL IMMEDIATE")  # run R7 now, so its error names this repayment
    conn.execute("SET CONSTRAINTS ALL DEFERRED")   # back to normal for whatever the caller saves next
    return repayment_id


@router.post("/groups/{group_id}/repayments", response_model=RepaymentOut, status_code=201)
def create_repayment(group_id: UUID, body: RepaymentIn, user: CurrentUser, conn: Conn):
    return _detail(conn, insert_repayment(conn, group_id, body, user["user_id"]))


@router.get("/repayments/{repayment_id}", response_model=RepaymentOut)
def get_repayment(repayment_id: int, user: CurrentUser, conn: Conn):
    row = conn.execute("SELECT group_id FROM repayments WHERE repayment_id = %s", (repayment_id,)).fetchone()
    if not row:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Repayment not found")
    require_member(conn, row["group_id"], user["user_id"])
    return _detail(conn, repayment_id)


@router.put("/repayments/{repayment_id}", response_model=RepaymentOut)
def update_repayment(repayment_id: int, body: RepaymentUpdateIn, user: CurrentUser, conn: Conn):
    old = _load_for_write(conn, repayment_id, user["user_id"])
    if old["is_deleted"]:
        raise HTTPException(status.HTTP_409_CONFLICT, "This repayment is deleted.")
    if old["version"] != body.version:
        raise HTTPException(status.HTTP_409_CONFLICT, "Someone else changed this repayment. Reload and try again.")

    old_allocs = {(a["debt_id"], a["paid_amount"], a["applied_amount"]) for a in conn.execute(
        "SELECT debt_id, paid_amount, applied_amount FROM repayment_allocations WHERE repayment_id = %s", (repayment_id,))}
    new_allocs = {(a.debt_id, Decimal(a.paid_amount), Decimal(a.applied_amount)) for a in body.allocations}
    money_changed = ((old["payer_id"], old["payee_id"], old["currency"], old["amount"])
                     != (body.payer_id, body.payee_id, body.currency, body.amount)) or old_allocs != new_allocs
    if money_changed:
        if old["transfer_id"] is not None:
            raise HTTPException(status.HTTP_409_CONFLICT,
                                "This repayment is part of a debt transfer: only the date and notes can change.")
        if old["settlement_mode"] == "simplified" and old["has_allocations"]:
            raise HTTPException(status.HTTP_409_CONFLICT,
                                "This repayment is from before the group switched to simplified mode: "
                                "only the date and notes can change.")
        # Remove the old allocations first, so the checks below see this
        # repayment's own payment as not yet made.
        conn.execute("DELETE FROM repayment_allocations WHERE repayment_id = %s", (repayment_id,))
        allocations = _check(conn, old, body, old)

    conn.execute(
        """
        UPDATE repayments
        SET payer_id = %s, payee_id = %s, currency = %s, amount = %s, repayment_date = %s, notes = %s
        WHERE repayment_id = %s AND version = %s
        """,
        (body.payer_id, body.payee_id, body.currency, body.amount, body.repayment_date, body.notes,
         repayment_id, body.version),
    )
    if money_changed:
        _write_allocations(conn, repayment_id, allocations)

    changed = [f for f in ("repayment_date", "notes") if old[f] != getattr(body, f)]
    write_audit(conn, actor_id=user["user_id"], entity_type="repayment", entity_id=repayment_id, action="update",
                group_id=old["group_id"],
                summary={"changed": changed + (["amounts/people"] if money_changed else [])})
    conn.execute("SET CONSTRAINTS ALL IMMEDIATE")
    return _detail(conn, repayment_id)


@router.delete("/repayments/{repayment_id}", status_code=204)
def delete_repayment(repayment_id: int, user: CurrentUser, conn: Conn):
    old = _load_for_write(conn, repayment_id, user["user_id"])
    if old["is_deleted"]:
        return
    if old["transfer_id"] is not None:
        raise HTTPException(status.HTTP_409_CONFLICT,
                            "This repayment is part of a debt transfer. Delete the transfer instead.")
    conn.execute("UPDATE repayments SET is_deleted = TRUE WHERE repayment_id = %s", (repayment_id,))
    write_audit(conn, actor_id=user["user_id"], entity_type="repayment", entity_id=repayment_id,
                action="delete", group_id=old["group_id"],
                summary={"payer_id": old["payer_id"], "payee_id": old["payee_id"], "amount": old["amount"]})
