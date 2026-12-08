# Database schema and how it differs from the revised proposal

## See the schema

- **Diagram:** [`schema-diagram.md`](schema-diagram.md), an ER diagram of every table, column, key and
  relationship. GitHub and VS Code (Markdown preview) draw it. It is generated from the running database,
  so it shows what really exists. Rebuild it after changing `db/schema.sql`:
  ```bash
  docker compose exec -T backend python -m scripts.schema_diagram > docs/schema-diagram.md
  ```
- **Source of truth:** [`db/schema.sql`](../db/schema.sql) (tables), [`db/constraints.sql`](../db/constraints.sql)
  (rules R1–R10 and views).
- **In the database:** `\d+ expenses` in the SQL shell (`docker compose exec postgres psql -U splitmate -d splitmate`).

## Compared with the revised proposal (checked 2026-12-08)

The table list in `proposal_revised.tex` (the relation schema figure) was compared column by column with the live database.

| | Result |
|---|---|
| Tables | Same 15 tables (names are lowercase plural in the DB: `USER` → `users`, `EXPENSE_SPLITTER` → `expense_splits`, …) |
| Columns | Same columns. Columns marked new (red) in the proposal exist; columns struck out in the proposal don't |
| Renamed | `USER.Password` → `users.password_hash` (it stores a bcrypt hash, never the password) |
| Types and allowed values | Small differences (UUID instead of `char(36)`, lowercase enum values, …): [proposal-mismatches.md §2](proposal-mismatches.md#2-data-dictionary-vs-dbschemasql) |
| Behaviour | Where the code does something the proposal doesn't say, or says differently: [proposal-mismatches.md §1](proposal-mismatches.md#1-behaviour) |

**In the database but not drawn as tables in the proposal** (the proposal describes them in words):

| What | Where | Details |
|---|---|---|
| Consistency triggers R1–R10 (amounts add up, no over-payment, members only, …) | `db/constraints.sql` | [rules.md](rules.md) |
| Views `v_debt_status` (unpaid / partial / settled) and `v_member_balances` | `db/constraints.sql` | [schema-changes.md](schema-changes.md) |
| CHECK constraints (positive amounts, valid enum values, payer ≠ payee, …) | `db/schema.sql` | [rules.md](rules.md) |
| Indexes | `db/indexes.sql` | [performance.md](performance.md) |

Why the schema changed between the first and the revised proposal (TA feedback: normalization, missing tables,
accounting consistency): [schema-changes.md](schema-changes.md).
