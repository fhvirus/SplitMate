# Features and their SQL (report §4.2.3)

Requirement: **≥10 features**, each with the SQL / NoSQL it runs and what happens after.
- **≥5** used by users or operators (the most common ones)
- **≥5** analysis queries for analysts / admins, with real decision value; **≥1 uses MongoDB**

Even where the code builds SQL in Python, write the full statement here.

## User / operator features

| # | Feature | Endpoint | Status |
|---|---|---|---|
| 1 | Create a group | `POST /api/groups` | Done |
| 2 | Add an expense (original mode, with debts) | `POST /api/groups/{id}/expenses` | TODO |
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

## Analysis queries

| # | Question | Uses | Status |
|---|---|---|---|
| A1 | TODO | PostgreSQL | TODO |
| A2 | TODO | PostgreSQL | TODO |
| A3 | TODO | PostgreSQL | TODO |
| A4 | TODO | PostgreSQL | TODO |
| A5 | Which features are used most, and at what hours? | MongoDB `activity_logs` | TODO |
