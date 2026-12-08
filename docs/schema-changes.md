# Schema changes since the proposal

TA feedback on the proposal: 「資料表設計沒有涵蓋到全部功能、需要確保帳務一致性，且未完全滿足正規化。」
(The table design doesn't cover every feature, accounting consistency must be guaranteed, and the schema isn't fully normalized.)

This file lists every change and the reason for it. Source of truth: `db/schema.sql`, `db/constraints.sql`.
Tests: `db/tests/consistency_test.sql` (16 cases at revision time; 37 now). Run with `docker compose exec backend pytest`; rule-by-rule map in [`rules.md`](rules.md).

**9 tables → 15 tables.**

---

## 1. Normalization (未完全滿足正規化)

| Problem in proposal | Why it's wrong | Change |
|---|---|---|
| `EXPENSE_SPLITTER.Split_method` | Key is (Expense_id, User_id), but the split method is chosen per expense, so it depends on `Expense_id` alone. That's a partial dependency, so the table isn't in 2NF. One expense could say "Equal" for Alice and "Exact" for Bob. | Moved to `expenses.split_method`. `expense_splits.weight` holds the per-person ratio input. |
| `EXCHANGE.Rate` + `From_amount` + `To_amount` | (From_amount, Rate) → To_amount, a dependency whose determinant isn't a key, so the BCNF claim in the proposal is false. They can disagree after an edit. | Dropped `rate`. Rate = `to_amount / from_amount` when needed. |
| `REPAYMENT.Group_id` + `REPAYMENT.Debt_id` | Debt_id → Expense → Group, so Group_id is transitively determined when Debt_id is set (3NF). | `debt_id` removed from `repayments` (see 3.3). `group_id` stays and is no longer derivable, because a repayment can be linked to 0 to N debts. |
| `REPAYMENT.Exchange_rate` | Only meaningful per settled debt, and derivable from the two amounts. | Replaced by `repayment_allocations(paid_amount, applied_amount)`. |
| `DEBT_ITEM.Status` | Derivable from the repayments made against the debt, so it can contradict them. | Removed. Computed in view `v_debt_status` (unpaid / partial / settled). |
| `EXPENSE.Transfer_id` + `REPAYMENT.Transfer_id` | Described a transfer entity (two groups, debtor, creditor, time) that had no table, so its attributes were implicit and duplicated. | New table `debt_transfers`. Both columns are now FKs to it, each `UNIQUE`. |

**Kept on purpose (controlled redundancy):** `expenses.amount` equals Σ`paid_amount` and Σ`owed_amount`, so in theory it's derivable. We keep it because it's the amount the user typed, it's what every list page displays (no aggregate per row), and rule **R1** below makes it impossible for the three to disagree.

## 2. Features without tables (資料表沒涵蓋全部功能)

| Feature in proposal | New table / column |
|---|---|
| 系統須保留每次異動的歷程 (keep a history of every change) | `audit_logs`: who, what entity, which action, when, with a JSONB summary. Written in the same transaction as the change, which is why it lives in Postgres and not MongoDB. |
| 跨群組移轉債務 (cross-group debt transfer) | `debt_transfers` |
| 匯率可採市場資料 (use market exchange rates) | `exchange_rates`: daily reference rates, filled from real historical ECB data. This is also our large real-data table. |
| ISO 4217 currency domain | `currencies` (FK target instead of a free-text `varchar(3)`) |
| 類別為選填 (optional category) | `categories` (operator-maintained) |
| 業務經營者 (operator role, required by the course) | `users.role` ∈ {user, operator} and `users.status` ∈ {active, suspended, deleted}. Operators maintain currencies, rates and categories, and can suspend users. |
| One repayment for several debts / partial repayment | `repayment_allocations` |
| When the group switched mode | `groups.mode_switched_at` |
| Concurrent edits (two clients edit one expense) | `version` column on `expenses`, `repayments` and `exchanges`, for optimistic locking |

## 3. Accounting consistency (帳務一致性)

Rules are enforced **in the database**, so a bug in the backend can't corrupt the books. Multi-row rules are `DEFERRABLE INITIALLY DEFERRED` constraint triggers: they run at COMMIT, after all rows of a record are written, and roll back the whole transaction on failure.

| Rule | What it prevents |
|---|---|
| R1 | An expense where Σpaid ≠ Σowed ≠ amount |
| R2 | Original-mode debts that don't match the expense's payers/splits |
| R3 | Payers, splitters or repayment parties who aren't current group members |
| R4 | Switching simplified → original |
| R5 | Debts or allocations in a simplified group; exchanges in an original group |
| R6 | Repaying someone else's debt, repaying across groups, or paying more than is owed |
| R7 | An original-mode repayment that isn't fully allocated to debts |
| R8 | Soft-deleting an expense that already has repayments |
| R9 | A transfer without exactly the right repayment (source) and expense (target) |
| R10 | Lost updates: every update bumps `version` |

### Concurrency points (for the report §4.2.3)
- **Over-payment race:** two clients repay the same debt at once. R6 takes `SELECT ... FOR UPDATE` on the `debt_items` row, so the second transaction waits and then sees the first one's allocation.
- **Edit conflict:** two clients edit the same expense. The backend runs `UPDATE ... WHERE expense_id = $1 AND version = $2`. If 0 rows are updated, it returns HTTP 409 and the client reloads.
- **Multi-row writes:** an expense with its payers, splits, debts and audit log row is written in one transaction.

## 4. Other fixes

- `USER` / `GROUP` are reserved words, so the tables are named `users` and `groups`.
- No `ON DELETE CASCADE` from users or groups. Business rows are soft-deleted (`is_deleted`, `users.status`). CASCADE is used only for detail rows whose parent is never hard-deleted. `repayment_allocations.debt_id` is RESTRICT, so a debt that has been paid can't silently disappear when an expense is edited.
- `CHECK`s added: `creditor_id <> debtor_id`, `payer_id <> payee_id`, `from_currency <> to_currency`, and `left_at >= joined_at`.

## 5. Final table list (15)

| # | Table | Expected size |
|---|---|---|
| 1 | `currencies` | ~30 (real ISO 4217) |
| 2 | `exchange_rates` | ~200k (real ECB daily history) |
| 3 | `categories` | ~15 |
| 4 | `users` | ~10k |
| 5 | `groups` | ~20k |
| 6 | `group_members` | ~80k |
| 7 | `debt_transfers` | ~5k |
| 8 | `expenses` | **~1M** (index benchmark target) |
| 9 | `expense_payers` | ~1.2M |
| 10 | `expense_splits` | ~3M |
| 11 | `debt_items` | ~2M |
| 12 | `repayments` | ~500k |
| 13 | `repayment_allocations` | ~600k |
| 14 | `exchanges` | ~50k |
| 15 | `audit_logs` | ~2M |

Sizes are targets for the data generator and are not decided yet.
