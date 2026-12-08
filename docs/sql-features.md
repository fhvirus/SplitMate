# Features and their SQL (report §4.2.3)

Requirement: **≥10 features**, each with the SQL / NoSQL it runs and what happens after.
- **≥5** used by users or operators (the most common ones)
- **≥5** analysis queries for analysts / admins, with real decision value; **≥1 uses MongoDB**

Even where the code builds SQL in Python, write the full statement here.

## User / operator features

| # | Feature | Endpoint | Status |
|---|---|---|---|
| 1 | Create a group | `POST /api/groups` | Done |
| 2 | Add an expense (original mode, with debts) | `POST /api/groups/{id}/expenses` | Done |
| 3 | Repay debts (with allocations) | `POST /api/groups/{id}/repayments` | Done |
| 4 | View balances (per currency; base-currency total later, D4) | `GET /api/groups/{id}/balances` | Done |
| 5 | Move a debt to another group | `POST /api/transfers` | TODO |
| 6 | Settlement suggestions | `GET /api/groups/{id}/suggestions` | Done |

### 1. Create a group

```sql
BEGIN;
INSERT INTO groups (group_name, base_currency, settlement_mode, created_by)
VALUES ($1, $2, $3, $4) RETURNING group_id;
INSERT INTO group_members (group_id, user_id) VALUES ($group_id, $4);
INSERT INTO audit_logs (group_id, actor_id, entity_type, entity_id, action, summary)
VALUES ($group_id, $4, 'group', $group_id, 'create', $summary);
COMMIT;
```

Result: a new group exists with its creator as the only member, and the change history has one entry.

### 2. Add an expense (original mode)

The backend first computes the owed amounts (`compute_splits`) and the debts (`generate_debts`), then:

```sql
BEGIN;
-- is the user a current member? (also gives the settlement mode)
SELECT g.* FROM groups g JOIN group_members m ON m.group_id = g.group_id
WHERE g.group_id = $group AND m.user_id = $me AND m.left_at IS NULL;
SELECT minor_unit, is_active FROM currencies WHERE code = $currency;

INSERT INTO expenses (group_id, title, expense_date, currency, amount, split_method, category_id, notes, created_by)
VALUES ($group, $title, $date, $currency, $amount, $method, $category, $notes, $me) RETURNING expense_id;
INSERT INTO expense_payers (expense_id, user_id, paid_amount) VALUES ($e, $payer, $paid);            -- per payer
INSERT INTO expense_splits (expense_id, user_id, owed_amount, weight) VALUES ($e, $user, $owed, $w); -- per person
INSERT INTO debt_items (expense_id, creditor_id, debtor_id, amount) VALUES ($e, $cred, $debt, $amt); -- per debt
INSERT INTO audit_logs (group_id, actor_id, entity_type, entity_id, action, summary)
VALUES ($group, $me, 'expense', $e, 'create', $summary);
SET CONSTRAINTS ALL IMMEDIATE;   -- rules R1 (totals) and R2 (debts) run here
COMMIT;
```

Result: the expense, its payers, splits and debts exist together, or (if any rule fails) none of them do.
Editing uses `SELECT … FOR UPDATE` on the expense and `UPDATE expenses … WHERE expense_id = $e AND version = $v` (0 rows → 409).

### 3. Repay debts (original mode, with allocations)

```sql
BEGIN;
SELECT g.* FROM groups g JOIN group_members m ON m.group_id = g.group_id
WHERE g.group_id = $group AND m.user_id = $me AND m.left_at IS NULL;
-- the debts being paid: right group, right people, their currency and what is left
SELECT v.debt_id, v.creditor_id, v.debtor_id, v.currency, v.remaining, c.minor_unit
FROM v_debt_status v JOIN currencies c ON c.code = v.currency
WHERE v.group_id = $group AND v.debt_id = ANY($debt_ids);

INSERT INTO repayments (group_id, payer_id, payee_id, currency, amount, repayment_date, notes, created_by)
VALUES ($group, $payer, $payee, $currency, $amount, $date, $notes, $me) RETURNING repayment_id;
-- one row per debt, in debt_id order. Trigger R6 locks the expense (FOR SHARE) and the
-- debt (FOR UPDATE), then checks people, group and Σ applied ≤ debt amount.
INSERT INTO repayment_allocations (repayment_id, debt_id, paid_amount, applied_amount)
VALUES ($r, $debt, $paid, $applied);
INSERT INTO audit_logs (group_id, actor_id, entity_type, entity_id, action, summary)
VALUES ($group, $me, 'repayment', $r, 'create', $summary);
SET CONSTRAINTS ALL IMMEDIATE;   -- R7: the allocations add up to the repayment
COMMIT;
```

Result: the debts' status in `v_debt_status` changes to partial or settled. If another client pays the same debt at the same moment, it waits for this transaction and is then rejected.

### 4. View balances (decision D2)

```sql
-- membership check as in feature 3, then:
SELECT user_id, currency, balance FROM v_member_balances
WHERE group_id = $group AND balance <> 0
ORDER BY currency, balance DESC, user_id;
```

`v_member_balances` (`db/constraints.sql`) sums, per member and currency: what is still unpaid on debts
(`v_debt_status.remaining`: + for the creditor, − for the debtor), plus the raw amounts of records from
simplified mode (expenses without debts, repayments without allocations, exchanges). A debt paid in
another currency therefore no longer shows in the balances. No rows are written.

### 6. Settlement suggestions (decision D3)

Original mode: one row per (debtor → creditor, currency) with the debts to allocate, oldest first.

```sql
SELECT v.debtor_id AS payer_id, v.creditor_id AS payee_id, v.currency,
       SUM(v.remaining) AS amount,
       array_agg(v.debt_id ORDER BY e.expense_date, v.debt_id) AS debt_ids
FROM v_debt_status v JOIN expenses e ON e.expense_id = v.expense_id
WHERE v.group_id = $group AND v.remaining > 0
GROUP BY v.debtor_id, v.creditor_id, v.currency
ORDER BY v.currency, payee_id, payer_id;
```

Simplified mode: the balances query of feature 4, then `services/settlement.suggest_repayments` matches,
per currency, the member who owes most with the member who is owed most until everyone is at 0
(at most n − 1 payments for n members with a balance). The client can turn a suggestion into a
repayment (feature 3) with one click.

## Analysis queries

| # | Question | Uses | Status |
|---|---|---|---|
| A1 | TODO | PostgreSQL | TODO |
| A2 | TODO | PostgreSQL | TODO |
| A3 | TODO | PostgreSQL | TODO |
| A4 | TODO | PostgreSQL | TODO |
| A5 | Which features are used most, and at what hours? | MongoDB `activity_logs` | TODO |
