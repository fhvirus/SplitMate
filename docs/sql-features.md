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
| 3 | Repay debts (with allocations) | `POST /api/groups/{id}/repayments` | TODO |
| 4 | View balances in base currency | `GET /api/groups/{id}/balances` | TODO |
| 5 | Move a debt to another group | `POST /api/transfers` | TODO |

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

## Analysis queries

| # | Question | Uses | Status |
|---|---|---|---|
| A1 | TODO | PostgreSQL | TODO |
| A2 | TODO | PostgreSQL | TODO |
| A3 | TODO | PostgreSQL | TODO |
| A4 | TODO | PostgreSQL | TODO |
| A5 | Which features are used most, and at what hours? | MongoDB `activity_logs` | TODO |
