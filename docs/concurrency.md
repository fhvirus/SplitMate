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

Rule checks that read another table lock what they read, for the same reason as R6:

| Race | Without a lock | With the lock (`db/constraints.sql`) | Test (`test_concurrency.py`) |
|---|---|---|---|
| Bob leaves while alice saves an expense shared with him | Both commit: bob is on a record made after he left (breaks R3) | `assert_member` reads the membership row `FOR SHARE`: the leave waits, or the save waits and then sees `left_at` | `test_leave_first_then_add_them_is_rejected` |
| The group switches to simplified while an expense with debts is saved | Both commit: debts in a simplified group (breaks R5) | `group_mode` reads the group row `FOR SHARE`: the switch waits, or the save waits and sees the new mode | `test_switch_first_then_add_debt_is_rejected` |

| Alice saves an expense shared with bob while he leaves | Bob leaves with a debt he can never repay (breaks R11) | The save holds `FOR SHARE` on bob's membership row (R3), so his leave waits; the R11 trigger then counts the new debt and rejects it | `test_add_first_then_leave_is_rejected` |

| A member switches to simplified while another saves an expense or repayment | The save read "original" at the start, then the DB rejects its debts/allocations: a confusing 422 | The create endpoints read the mode with `group_mode()` (`FOR SHARE`) before doing anything: the switch waits for the save, or the save waits and then uses the new mode (no debts) | `test_switch_while_saving_an_expense` |

Why the foreign key doesn't already do this: inserting an expense takes only `FOR KEY SHARE` on its group, and changing `settlement_mode` (not a key column) takes `FOR NO KEY UPDATE`; those two don't conflict.

## Demo script (≥2 clients)

Two browser windows on the same laptop (one normal, one private, so each has its own login), same group.
Full click-through: [demo-checklist.md](demo-checklist.md).

1. **Both repay the same debt at once (works in the web app).** Log in as bob in both windows, open the group,
   click **Fill payoff** on bob's suggestion in both, then **Save payoff** in both as close together as possible.
   One saves; the other shows "debt …: already settled …, cannot apply … more". The row lock in rule R6
   (`SELECT … FOR UPDATE` on the debt) makes the second transaction wait and then see the first payment.
   Reload the losing window to see the single payoff. Checked in Chrome on 2026-12-13.
2. **Both edit the same expense (API only for now).** The web app has no edit form yet, so show it in
   `/docs` (Swagger) in two windows: `PUT /api/expenses/{id}` twice with the same `version`. The first returns
   200, the second 409 "Someone else changed this expense. Reload and try again." (optimistic locking, R10).
3. **Leave while owing (works in the web app).** carol clicks **Leave** while she still owes: "You still have an
   unsettled balance …". Rule R11 reads the balances after locking her membership row.
