# Performance: indexes and query optimization (report §4.2.3)

Requirement: for the most complex / slowest SQL above, show
1. what analysis and optimization we did (e.g. compare ≥2 ways to write it),
2. which indexes we created, with the exact `CREATE INDEX`,
3. how much faster it got.

Do this on the large data set (≥1M rows in `expenses`).

## Method

```sql
EXPLAIN (ANALYZE, BUFFERS) <query>;   -- run 3×, report the median
```

## Baseline indexes

`db/indexes.sql` (FK lookups; Postgres doesn't index FKs automatically).

## Experiments

| Query | Version | Indexes | Time (ms) | Plan notes |
|---|---|---|---|---|
| `v_debt_status` for one group | v1: `LEFT JOIN (SELECT debt_id, SUM(...) … GROUP BY debt_id)` | `idx_allocations_debt` | TODO (1M rows) | Sums **every** allocation in the DB, then joins: Seq Scan + HashAggregate on `repayment_allocations` |
| `v_debt_status` for one group | v2 (current): `LEFT JOIN LATERAL (… WHERE a.debt_id = d.debt_id)` | `idx_allocations_debt` | TODO (1M rows) | Index scan per debt of the group only |
| TODO | | | | |
