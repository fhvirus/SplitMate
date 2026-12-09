# Features and their SQL (report §4.2.3)

Requirement (spec `DB115-1_project.pdf` §4.2.3, p.6; tracked as P11 in [requirements.md](requirements.md)):
**≥10 features**, each with the SQL / NoSQL it runs **and what happens in the system after it runs**.
- **≥5 user / operator features** (一般使用者 or 業務經營者), the **most used** ones in the system.
- **≥5 analysis features** run by a **data analyst or system administrator directly on the database**
  (§3.1 p.3: they don't use the system, so these need **no endpoint or page**, only the query).
  They should be **reasonably complex** and **help operating decisions**; **≥1 uses the NoSQL database**
  (write the MongoDB query too).
- Write the full SQL even where code builds it in Python.

The slowest / most complex of these is the one to optimize in [performance.md](performance.md) (§4.2.3 p.6–7).

## User / operator features

| # | Feature | Endpoint | Status |
|---|---|---|---|
| 1 | Create a group | `POST /api/groups` | Done |
| 2 | Add an expense (original mode, with debts) | `POST /api/groups/{id}/expenses` | Done |
| 3 | Repay debts (with allocations) | `POST /api/groups/{id}/repayments` | Done |
| 4 | View balances (per currency; base-currency total later, D4) | `GET /api/groups/{id}/balances` | Done |
| 5 | Move a debt to another group | `POST /api/transfers` | TODO |
| 6 | Settlement suggestions | `GET /api/groups/{id}/suggestions` | Done |
| 7 | Switch a group to simplified mode | `PATCH /api/groups/{id}/settlement-mode` | Done |
| 8 | My records across groups | `GET /api/me/records` | Done |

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

### 7. Switch a group to simplified mode

```sql
BEGIN;
-- membership check, then (waits for saves running in this group: they hold the group row FOR SHARE)
UPDATE groups SET settlement_mode = 'simplified'
WHERE group_id = $group AND settlement_mode = 'original'
RETURNING group_id;          -- trigger R4 sets mode_switched_at; no row = already simplified
INSERT INTO audit_logs (group_id, actor_id, entity_type, entity_id, action, summary)
VALUES ($group, $me, 'group', $group, 'switch', '{"settlement_mode": ["original", "simplified"]}');  -- only if a row came back
COMMIT;
```

Result: the group is in simplified mode from now on (never back), with the switch time recorded and one history
entry. New expenses create no debts; unpaid debts from before stay and count in the balances (D2).

### 8. My records across groups

```sql
WITH my_groups AS (
    SELECT m.group_id, g.group_name FROM group_members m JOIN groups g USING (group_id)
    WHERE m.user_id = $me AND m.left_at IS NULL AND ($group IS NULL OR m.group_id = $group)
)
SELECT * FROM (
    SELECT 'expense' AS kind, e.expense_id AS record_id, e.group_id, mg.group_name,
           e.expense_date AS record_date, e.title, e.currency, e.amount, e.is_deleted,
           COALESCE((SELECT paid_amount FROM expense_payers p WHERE p.expense_id = e.expense_id AND p.user_id = $me), 0)
         - COALESCE((SELECT owed_amount FROM expense_splits s WHERE s.expense_id = e.expense_id AND s.user_id = $me), 0) AS my_net
    FROM expenses e JOIN my_groups mg USING (group_id)
    WHERE e.expense_id IN (SELECT expense_id FROM expense_payers WHERE user_id = $me
                           UNION SELECT expense_id FROM expense_splits WHERE user_id = $me)
    UNION ALL
    SELECT 'repayment', r.repayment_id, r.group_id, mg.group_name, r.repayment_date, NULL, r.currency, r.amount,
           r.is_deleted, CASE WHEN r.payer_id = $me THEN r.amount ELSE -r.amount END
    FROM repayments r JOIN my_groups mg USING (group_id)
    WHERE $me IN (r.payer_id, r.payee_id)
    UNION ALL
    SELECT 'exchange', x.exchange_id, x.group_id, mg.group_name, x.exchange_date, NULL, x.from_currency, x.from_amount,
           x.is_deleted, NULL
    FROM exchanges x JOIN my_groups mg USING (group_id)
    WHERE $me IN (x.user_a_id, x.user_b_id)
) rec
WHERE $include_deleted OR NOT rec.is_deleted
ORDER BY record_date DESC, kind, record_id DESC
LIMIT $limit OFFSET $offset;
```

Result: read only. The user sees one list of everything they took part in, newest first, with `my_net`
(how each record moved their balance). Uses the indexes on `expense_payers(user_id)` and `expense_splits(user_id)`. A candidate for the
index experiments at 1M rows (`docs/performance.md`).

## Analysis queries

| # | Question | Uses | Status |
|---|---|---|---|
| A1 | Top spending categories by currency | PostgreSQL | Done |
| A2 | Groups with long-outstanding debts | PostgreSQL | Done |
| A3 | Average repayment time by currency | PostgreSQL | Done |
| A4 | Monthly cross-currency usage | PostgreSQL | Done |
| A5 | Which features are used most, and at what hours? | MongoDB `activity_logs` (write the aggregation pipeline) | TODO |


### A1. Top spending categories by currency

```sql
WITH category_spending AS (
    SELECT
        e.currency,
        COALESCE(c.name, 'Uncategorized') AS category,
        COUNT(*) AS expense_count,
        SUM(e.amount) AS total_spending
    FROM expenses e
    LEFT JOIN categories c
        ON e.category_id = c.category_id
    WHERE NOT e.is_deleted
    GROUP BY e.currency, c.name
),
ranked AS (
    SELECT *,
        RANK() OVER (
            PARTITION BY currency
            ORDER BY total_spending DESC
        ) AS spending_rank
    FROM category_spending
)
SELECT *
FROM ranked
WHERE spending_rank <= 3
ORDER BY currency, spending_rank, category;
```

Result: Identifies the three highest-ranked spending categories in each currency.

This is a read-only analysis query. No database rows are modified.


### A2. Groups with long-outstanding debts

```sql
SELECT
    g.group_id,
    g.group_name,
    v.currency,
    COUNT(*) AS outstanding_debts,
    COUNT(DISTINCT v.debtor_id) AS debtor_count,
    SUM(v.remaining) AS total_outstanding,
    MAX(CURRENT_DATE - e.expense_date) AS oldest_debt_days
FROM v_debt_status v
JOIN expenses e
    ON e.expense_id = v.expense_id
JOIN groups g
    ON g.group_id = v.group_id
WHERE v.remaining > 0
    AND e.expense_date < CURRENT_DATE - 90
GROUP BY g.group_id, g.group_name, v.currency
ORDER BY outstanding_debts DESC, oldest_debt_days DESC,
    g.group_id, v.currency
LIMIT 50;
```

Result: Identifies groups with individually tracked debts outstanding for more than 90 days.

This is a read-only analysis query. No database rows are modified.


### A3. Average repayment time by currency

```sql
WITH settled_debts AS (
    SELECT
        d.debt_id,
        e.currency,
        e.expense_date,
        MAX(r.repayment_date) AS settled_date
    FROM debt_items d
    JOIN expenses e
        ON e.expense_id = d.expense_id
    JOIN repayment_allocations a
        ON a.debt_id = d.debt_id
    JOIN repayments r
        ON r.repayment_id = a.repayment_id
    WHERE NOT e.is_deleted
        AND NOT r.is_deleted
    GROUP BY d.debt_id, d.amount,
        e.currency, e.expense_date
    HAVING SUM(a.applied_amount) = d.amount
)
SELECT
    currency,
    COUNT(*) AS settled_debt_count,
    ROUND(AVG(settled_date - expense_date), 2)
        AS avg_repayment_days,
    MIN(settled_date - expense_date)
        AS min_repayment_days,
    MAX(settled_date - expense_date)
        AS max_repayment_days
FROM settled_debts
GROUP BY currency
ORDER BY avg_repayment_days DESC;
```

Result: Measures the average number of days required to fully settle a debt in each currency.

This is a read-only analysis query. No database rows are modified.


### A4. Monthly cross-currency usage

```sql
SELECT
    DATE_TRUNC('month', e.expense_date)::DATE AS month,
    COUNT(*) AS total_expenses,
    COUNT(*) FILTER (
        WHERE e.currency <> g.base_currency
    ) AS cross_currency_expenses,
    ROUND(
        100.0 * COUNT(*) FILTER (
            WHERE e.currency <> g.base_currency
        ) / COUNT(*),
        2
    ) AS cross_currency_percentage,
    COUNT(DISTINCT e.currency) AS currencies_used
FROM expenses e
JOIN groups g
    ON g.group_id = e.group_id
WHERE NOT e.is_deleted
GROUP BY DATE_TRUNC('month', e.expense_date)
ORDER BY month;
```

Result: Measures the percentage of expenses whose currency differs from the group base currency.

This is a read-only analysis query. No database rows are modified.

A2 optimization and benchmark results are documented in [performance.md](performance.md).
