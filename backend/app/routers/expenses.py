"""Expenses (支出): create, list, view, edit, soft delete.

Rules (full list with tests: docs/rules.md):
  * Only current members of the group can see or change its expenses (404 otherwise).
  * Payers and splits are checked here first for clear messages
    (services/settlement.py), then again by the DB at COMMIT (R1, R2, R3).
  * Original mode: debts are generated from payers/splits (generate_debts).
  * Edit = optimistic locking: the client sends the `version` it saw; if
    someone saved in between -> 409, reload and try again.
  * Decision D1: once an expense has repayments, only title, date, category
    and notes can change (money edits -> 409). The same applies to an
    expense from before a switch to simplified mode (its debts can't be
    regenerated, rule R5), and to the target expense of a transfer.
  * Delete is soft (is_deleted = TRUE) and blocked while repayments exist (R8).
"""

from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, status
from psycopg import Connection

from ..auth import Conn, CurrentUser
from ..deps import currency_minor_unit, require_member
from ..schemas import ExpenseDetailOut, ExpenseIn, ExpenseOut, ExpenseUpdateIn
from ..services.audit import write_audit
from ..services.settlement import check_payers, compute_splits, generate_debts

router = APIRouter(tags=["expenses"])

# Same meaning as rule R8: a non-deleted repayment is allocated to one of the expense's debts.
HAS_REPAYMENTS = """
    EXISTS (SELECT 1 FROM debt_items d
            JOIN repayment_allocations a ON a.debt_id = d.debt_id
            JOIN repayments r ON r.repayment_id = a.repayment_id AND NOT r.is_deleted
            WHERE d.expense_id = e.expense_id)
"""

EXPENSE_SELECT = f"""
    SELECT e.expense_id, e.group_id, e.title, e.expense_date, e.currency, e.amount,
           e.split_method, e.category_id, c.name AS category, e.notes, e.transfer_id,
           e.created_by, e.created_at, e.updated_at, e.version, e.is_deleted,
           {HAS_REPAYMENTS} AS has_repayments
    FROM expenses e
    LEFT JOIN categories c ON c.category_id = e.category_id
"""


def _attach_people(conn: Connection, rows: list[dict]) -> list[dict]:
    """Add payers and splits to each expense row: 2 queries for the whole page."""
    ids = [r["expense_id"] for r in rows]
    by_id = {r["expense_id"]: {**r, "payers": [], "splits": []} for r in rows}
    for p in conn.execute(
        "SELECT expense_id, user_id, paid_amount FROM expense_payers WHERE expense_id = ANY(%s) ORDER BY user_id",
        (ids,),
    ):
        by_id[p.pop("expense_id")]["payers"].append(p)
    for s in conn.execute(
        "SELECT expense_id, user_id, owed_amount, weight FROM expense_splits WHERE expense_id = ANY(%s) ORDER BY user_id",
        (ids,),
    ):
        by_id[s.pop("expense_id")]["splits"].append(s)
    return [by_id[i] for i in ids]


def _detail(conn: Connection, expense_id: int) -> dict:
    row = conn.execute(EXPENSE_SELECT + "WHERE e.expense_id = %s", (expense_id,)).fetchone()
    out = _attach_people(conn, [row])[0]
    out["debts"] = conn.execute(
        """
        SELECT debt_id, creditor_id, debtor_id, amount, settled, remaining, status
        FROM v_debt_status WHERE expense_id = %s ORDER BY debt_id
        """,
        (expense_id,),
    ).fetchall()
    return out


def _load_for_write(conn: Connection, expense_id: int, user_id: int) -> dict:
    """The expense row, locked until COMMIT, if the user is a current member of its group.

    FOR UPDATE: a repayment against this expense (rule R6 reads the expense
    FOR SHARE) waits until we're done, so "has repayments" can't change
    between our check and our write.
    """
    row = conn.execute(
        f"""
        SELECT e.*, g.settlement_mode, {HAS_REPAYMENTS} AS has_repayments,
               EXISTS (SELECT 1 FROM debt_items d WHERE d.expense_id = e.expense_id) AS has_debts
        FROM expenses e
        JOIN groups g ON g.group_id = e.group_id
        JOIN group_members m ON m.group_id = e.group_id AND m.user_id = %s AND m.left_at IS NULL
        WHERE e.expense_id = %s
        FOR UPDATE OF e
        """,
        (user_id, expense_id),
    ).fetchone()
    if not row:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Expense not found")
    return row


def _check_reference(conn: Connection, body: ExpenseIn, old: dict | None) -> int:
    """Currency and category must exist and be active (a deactivated one can
    stay on an old expense, but can't be newly chosen). Returns minor_unit."""
    minor_unit = currency_minor_unit(conn, body.currency, old and old["currency"])
    if body.category_id is not None and (old is None or old["category_id"] != body.category_id):
        cat = conn.execute("SELECT is_active FROM categories WHERE category_id = %s", (body.category_id,)).fetchone()
        if not cat or not cat["is_active"]:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"Unknown or inactive category: {body.category_id}")
    return minor_unit


def _money(body: ExpenseIn, minor_unit: int) -> tuple[list[dict], list[dict]]:
    """Checked payers and splits with final owed amounts (raises SplitError -> 422)."""
    payers = [p.model_dump() for p in body.payers]
    check_payers(body.amount, payers, minor_unit)
    raw = [s.model_dump() for s in body.splits]
    owed = compute_splits(body.amount, body.split_method, raw, minor_unit)
    splits = [{"user_id": s["user_id"], "owed_amount": o,
               "weight": s["weight"] if body.split_method == "ratio" else None}
              for s, o in zip(raw, owed)]
    return payers, splits


def _write_money(conn: Connection, expense_id: int, mode: str, payers: list[dict], splits: list[dict]) -> None:
    conn.cursor().executemany(
        "INSERT INTO expense_payers (expense_id, user_id, paid_amount) VALUES (%s, %s, %s)",
        [(expense_id, p["user_id"], p["paid_amount"]) for p in payers],
    )
    conn.cursor().executemany(
        "INSERT INTO expense_splits (expense_id, user_id, owed_amount, weight) VALUES (%s, %s, %s, %s)",
        [(expense_id, s["user_id"], s["owed_amount"], s["weight"]) for s in splits],
    )
    if mode == "original":
        debts = generate_debts(payers, splits)
        if debts:
            conn.cursor().executemany(
                "INSERT INTO debt_items (expense_id, creditor_id, debtor_id, amount) VALUES (%s, %s, %s, %s)",
                [(expense_id, d["creditor_id"], d["debtor_id"], d["amount"]) for d in debts],
            )


def _same_money(conn: Connection, old: dict, body: ExpenseIn, payers: list[dict], splits: list[dict]) -> bool:
    if (old["amount"], old["currency"], old["split_method"]) != (body.amount, body.currency, body.split_method):
        return False
    old_payers = {(r["user_id"], r["paid_amount"]) for r in conn.execute(
        "SELECT user_id, paid_amount FROM expense_payers WHERE expense_id = %s", (old["expense_id"],))}
    old_splits = {(r["user_id"], r["owed_amount"], r["weight"]) for r in conn.execute(
        "SELECT user_id, owed_amount, weight FROM expense_splits WHERE expense_id = %s", (old["expense_id"],))}
    return (old_payers == {(p["user_id"], Decimal(p["paid_amount"])) for p in payers}
            and old_splits == {(s["user_id"], s["owed_amount"], s["weight"]) for s in splits})


@router.get("/groups/{group_id}/expenses", response_model=list[ExpenseOut])
def list_expenses(
    group_id: UUID, user: CurrentUser, conn: Conn,
    include_deleted: bool = True,  # deleted ones are shown with a 「已刪除」 style
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    require_member(conn, group_id, user["user_id"])
    rows = conn.execute(
        EXPENSE_SELECT + """
        WHERE e.group_id = %s AND (%s OR NOT e.is_deleted)
        ORDER BY e.expense_date DESC, e.expense_id DESC
        LIMIT %s OFFSET %s
        """,
        (group_id, include_deleted, limit, offset),
    ).fetchall()
    return _attach_people(conn, rows)


def insert_expense(conn: Connection, group_id: UUID, body: ExpenseIn, actor_id: int,
                   transfer_id: UUID | None = None) -> int:
    """Check and save one expense with payers, splits and debts; return its id.
    Shared with the debt-transfer endpoint (the target-group half of a transfer)."""
    group = require_member(conn, group_id, actor_id)
    # Read the mode with a lock (group_mode, FOR SHARE): a concurrent switch to
    # simplified waits for this save, or this save sees the new mode.
    group["settlement_mode"] = conn.execute("SELECT group_mode(%s) AS m", (group_id,)).fetchone()["m"]
    minor_unit = _check_reference(conn, body, None)
    payers, splits = _money(body, minor_unit)
    expense_id = conn.execute(
        """
        INSERT INTO expenses (group_id, title, expense_date, currency, amount, split_method,
                              category_id, notes, created_by, transfer_id)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        RETURNING expense_id
        """,
        (group_id, body.title, body.expense_date, body.currency, body.amount, body.split_method,
         body.category_id, body.notes, actor_id, transfer_id),
    ).fetchone()["expense_id"]
    _write_money(conn, expense_id, group["settlement_mode"], payers, splits)
    write_audit(conn, actor_id=actor_id, entity_type="expense", entity_id=expense_id,
                action="create", group_id=group_id, summary=body.model_dump())
    return expense_id


@router.post("/groups/{group_id}/expenses", response_model=ExpenseDetailOut, status_code=201)
def create_expense(group_id: UUID, body: ExpenseIn, user: CurrentUser, conn: Conn):
    expense_id = insert_expense(conn, group_id, body, user["user_id"])
    conn.execute("SET CONSTRAINTS ALL IMMEDIATE")  # run R1/R2 now, so the detail below is what gets committed
    return _detail(conn, expense_id)


@router.get("/expenses/{expense_id}", response_model=ExpenseDetailOut)
def get_expense(expense_id: int, user: CurrentUser, conn: Conn):
    row = conn.execute("SELECT group_id FROM expenses WHERE expense_id = %s", (expense_id,)).fetchone()
    if not row:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Expense not found")
    require_member(conn, row["group_id"], user["user_id"])  # 404 for non-members too
    return _detail(conn, expense_id)


@router.put("/expenses/{expense_id}", response_model=ExpenseDetailOut)
def update_expense(expense_id: int, body: ExpenseUpdateIn, user: CurrentUser, conn: Conn):
    old = _load_for_write(conn, expense_id, user["user_id"])
    if old["is_deleted"]:
        raise HTTPException(status.HTTP_409_CONFLICT, "This expense is deleted.")
    if old["version"] != body.version:
        raise HTTPException(status.HTTP_409_CONFLICT, "Someone else changed this expense. Reload and try again.")

    minor_unit = _check_reference(conn, body, old)
    payers, splits = _money(body, minor_unit)
    money_changed = not _same_money(conn, old, body, payers, splits)
    if money_changed:
        if old["has_repayments"]:
            raise HTTPException(status.HTTP_409_CONFLICT,
                                "This expense has repayments: only the title, date, category and notes can change. "
                                "Delete its repayments first to change amounts or people.")
        if old["transfer_id"] is not None:
            raise HTTPException(status.HTTP_409_CONFLICT,
                                "This expense comes from a debt transfer: only the title, date, category and notes can change.")
        if old["settlement_mode"] == "simplified" and old["has_debts"]:
            raise HTTPException(status.HTTP_409_CONFLICT,
                                "This expense is from before the group switched to simplified mode: "
                                "only the title, date, category and notes can change.")

    updated = conn.execute(
        """
        UPDATE expenses
        SET title = %s, expense_date = %s, currency = %s, amount = %s, split_method = %s,
            category_id = %s, notes = %s
        WHERE expense_id = %s AND version = %s
        RETURNING expense_id
        """,
        (body.title, body.expense_date, body.currency, body.amount, body.split_method,
         body.category_id, body.notes, expense_id, body.version),
    ).fetchone()
    if not updated:  # can't happen while we hold the row lock; kept as the documented safety net
        raise HTTPException(status.HTTP_409_CONFLICT, "Someone else changed this expense. Reload and try again.")

    if money_changed:
        # Only allocations of DELETED repayments can still point at these debts
        # (live ones were refused above). They go with the old debts.
        conn.execute(
            "DELETE FROM repayment_allocations WHERE debt_id IN (SELECT debt_id FROM debt_items WHERE expense_id = %s)",
            (expense_id,),
        )
        for table in ("debt_items", "expense_payers", "expense_splits"):  # constant names, not user input
            conn.execute(f"DELETE FROM {table} WHERE expense_id = %s", (expense_id,))
        _write_money(conn, expense_id, old["settlement_mode"], payers, splits)

    changed = [f for f in ("title", "expense_date", "category_id", "notes") if old[f] != getattr(body, f)]
    write_audit(conn, actor_id=user["user_id"], entity_type="expense", entity_id=expense_id, action="update",
                group_id=old["group_id"],
                summary={"changed": changed + (["amounts/people"] if money_changed else [])})
    conn.execute("SET CONSTRAINTS ALL IMMEDIATE")
    return _detail(conn, expense_id)


@router.delete("/expenses/{expense_id}", status_code=204)
def delete_expense(expense_id: int, user: CurrentUser, conn: Conn):
    old = _load_for_write(conn, expense_id, user["user_id"])
    if old["is_deleted"]:
        return  # already deleted: nothing to do
    if old["has_repayments"]:
        raise HTTPException(status.HTTP_409_CONFLICT, "This expense has repayments. Delete those first.")
    if old["transfer_id"] is not None:
        raise HTTPException(status.HTTP_409_CONFLICT,
                            "This expense comes from a debt transfer. Delete the transfer instead.")
    conn.execute("UPDATE expenses SET is_deleted = TRUE WHERE expense_id = %s", (expense_id,))
    write_audit(conn, actor_id=user["user_id"], entity_type="expense", entity_id=expense_id,
                action="delete", group_id=old["group_id"], summary={"title": old["title"]})
