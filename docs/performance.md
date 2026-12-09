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

## Package A — Large-scale debt analysis (A2)

### Dataset

- PostgreSQL 16
- 1,000,000 expenses
- 2,087,852 debt items
- 821,253 repayments
- 731,045 repayment allocations
- 10,000 users
- 20,000 groups
- Database size before experimental indexes: 1811 MB

### Baseline analysis

Among the four PostgreSQL analysis queries, A2 was the
slowest in the initial execution.

The original query uses v_debt_status to calculate
outstanding debts older than 90 days.

The baseline execution plan showed:

- 1,828,227 executions of the correlated aggregate.
- Repeated index lookups on repayment allocations.
- Two scans of the expenses table.
- External merge sorting and temporary disk I/O.
- 8,509,352 shared buffer hits.

### Index optimization

Two experimental indexes were created:

```sql
CREATE INDEX idx_allocations_debt_cover
ON repayment_allocations (debt_id)
INCLUDE (repayment_id, applied_amount);

CREATE INDEX idx_repayments_active_cover
ON repayments (repayment_id)
WHERE NOT is_deleted;
```

The first is a covering index containing the columns
needed to calculate repayment allocations.

The second is a partial index containing only active
repayments.

### Query rewriting

Version 1 uses the existing LATERAL subquery in
v_debt_status to calculate repayments for each debt.

Version 2 aggregates repayment allocations by debt_id
first, then joins the aggregated results with debt_items
and expenses. It also avoids joining expenses twice.

SQL files:

- db/analysis/a2.sql
- db/analysis/a2_v2.sql

### Benchmark results

Each configuration was executed three times using
EXPLAIN (ANALYZE, BUFFERS). The median execution time
was used for comparison.

| Configuration | Run 1 (ms) | Run 2 (ms) | Run 3 (ms) | Median (ms) | Reduction |
|---|---:|---:|---:|---:|---:|
| Baseline | 5700.153 | 5072.862 | 5569.715 | 5569.715 | - |
| Index only | 4309.126 | 4091.510 | 4465.637 | 4309.126 | 22.63% |
| Rewrite only | 3505.664 | 3122.316 | 3217.241 | 3217.241 | 42.24% |
| Index + rewrite | 3055.493 | 3000.457 | 4808.685 | 3055.493 | 45.14% |

### Correctness verification

Both SQL versions returned identical results on the
benchmark dataset, verified by comparing their CSV
outputs using diff.

### Conclusion

The combined optimization reduced median execution
time from 5569.715 ms to 3055.493 ms, a reduction of
45.14%, or approximately 1.82x speedup.

Query rewriting contributed more improvement than
indexing alone. The combined configuration achieved
the lowest median execution time.

The experiments used synthetic transaction data.
Cache conditions were not fully controlled, and
execution times varied between runs.

Raw execution plans are stored in
db/analysis/benchmark/.

The benchmark can be reproduced using:

    bash db/analysis/run_benchmark.sh

### Index usage verification

All three index-only benchmark runs used:

- Index Only Scan on idx_allocations_debt_cover.
- Index Only Scan on idx_repayments_active_cover.
- Zero heap fetches for both indexes.

The rewritten query did not show scans using these
two experimental indexes. Its improvement primarily
comes from query restructuring.

Both indexes are retained in db/indexes.sql because
they improved the original query. Additional storage
and index maintenance costs should be considered.
