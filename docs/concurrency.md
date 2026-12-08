# Transactions and concurrency control (report §4.2.3)

| Where | Problem | How we handle it | Where in code |
|---|---|---|---|
| Every write request | Half-written records | One transaction per request: commit at the end, rollback on any error | `backend/app/db.py` `get_conn` |
| Expense with payers/splits/debts | Totals don't add up | Deferred constraint triggers R1/R2 checked at COMMIT | `db/constraints.sql` |
| Two clients repay the same debt | Over-payment | Trigger R6 locks the debt row (`SELECT … FOR UPDATE`); the second waits, then sees the debt settled and is rejected | `db/constraints.sql`; tested in `test_concurrency.py::test_two_repayments_of_the_same_debt_at_once` |
| A repayment and an edit of the same expense | Deadlock (each waits for the other's lock) | Everything locks the expense first, then its debts. If Postgres still detects a deadlock, it cancels one transaction; the backend answers 409 "try again" | `db/constraints.sql` `allocation_checks`, `backend/app/main.py` |
| One client deletes an expense while another repays it | A payment against a deleted expense, which then counts nowhere | Trigger R6 reads the expense `FOR SHARE`. If the delete locked the row first, the repayment waits and then sees `is_deleted`; if the repayment locked first, the delete waits and R8 then sees the repayment | `db/constraints.sql`; tested in `backend/tests/test_concurrency.py` |
| Two clients edit the same expense | Lost update | Optimistic locking: the client sends the `version` it saw; the backend locks the row (`SELECT … FOR UPDATE`), compares the version, then `UPDATE … WHERE version = $v`. A mismatch or 0 rows → HTTP 409 "reload" | `routers/expenses.py`; tested in `test_expenses.py::test_stale_version_is_a_conflict` |
| Cross-group transfer | Only one side written | Both sides in one transaction, rule R9 at COMMIT | `routers/transfers.py` (TODO) |

## Demo script (≥2 clients)

TODO: two browser windows, two users, same group:
1. Both open the same expense, both edit, second save shows "edited by someone else".
2. Both repay the same debt at once, second is rejected.
