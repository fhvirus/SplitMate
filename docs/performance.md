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
| `v_debt_status` for one group | v1: `LEFT JOIN (SELECT debt_id, SUM(...) … GROUP BY debt_id)` | `idx_allocations_debt_cover`, `idx_repayments_active_cover` | 2470 | Sums **every** allocation in the DB (731k rows), then joins: Seq Scan + HashAggregate on `repayment_allocations` |
| `v_debt_status` for one group | v2 (current): `LEFT JOIN LATERAL (… WHERE a.debt_id = d.debt_id)` | same | 3.7 | Index Only Scan on both indexes, once per debt of the group only (370 debts) |

Measured on the restored backup (2026-12-10), on the group with the most debts
(`cc138836-…`, 370 debts), median of 3 runs. Plans:
`db/analysis/benchmark/one_group_groupby.txt`, `one_group_lateral.txt`. This is why the API keeps the LATERAL view,
even though GROUP BY wins for the whole-database A2 below.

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
- 8,509,820 shared buffer hits (run 3, the median run).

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

Both SQL versions return identical rows on the benchmark
dataset. `run_benchmark.sh` checks this before timing
(`EXCEPT ALL` both ways) and stops if they differ.

### Conclusion

The combined optimization reduced median execution
time from 5569.715 ms to 3055.493 ms, a reduction of
45.14%, or approximately 1.82x speedup.

Query rewriting gave most of the gain. Index + rewrite
had the lowest median, but the indexes did not cause
that gap: the rewritten query has the same plan with and
without them and uses neither (compare `rewrite_only_*`
with `index_and_rewrite_*`). The gap is smaller than the
spread between runs of one configuration (rewrite only:
3122 to 3506 ms), so three runs can't tell the two
apart, and a rerun on a second machine found them equal.
So the combined result is the rewrite's gain. The two
indexes speed up the original query (index only) and the
API's per-group reads of `v_debt_status`, not A2 v2.

This holds while the plan stays the same. With other
Postgres settings or data, the planner could choose
another plan for A2 v2, for example reading allocations
in `debt_id` order from `idx_allocations_debt_cover`.
Only then can the indexes change its time, so check the
plan for `idx_` before crediting an index.

The experiments used synthetic transaction data.
Cache conditions were not fully controlled, and
execution times varied between runs.

Raw execution plans are stored in
db/analysis/benchmark/. `a1_before.txt`, `a3_before.txt`
and `a4_before.txt` are single reference runs of the other
analysis queries (168 / 1452 / 688 ms), which were not
optimized.

To reproduce:
1. Restore the backup into `splitmate_bench`
   ([db/backup/README.md](../db/backup/README.md#restoring)). A fresh generator run gives different rows:
   [data-generation.md](data-generation.md#reproduce).
2. Run `bash db/analysis/run_benchmark.sh`. It overwrites the `baseline_*`, `rewrite_only_*`, `index_only_*` and
   `index_and_rewrite_*` files in `db/analysis/benchmark/`.

The script first runs `VACUUM ANALYZE` (index-only scans need it, see below) and stops if A2 and A2 v2 return
different rows.

Rerun on a second machine (8 cores, restored backup, 2026-12-10): medians 9343 / 8257 / 5317 / 5155 ms for baseline /
index only / rewrite only / index + rewrite: −12%, −43%, −45%. The rewrite's gain matches. The index-only gain was smaller
there.

Timings depend on the machine and on the Postgres memory limit (`PG_MEM_LIMIT`, default 1 GB). Compare the ratios
between configurations, not the milliseconds.

### Index usage verification

All three index-only benchmark runs used:

- Index Only Scan on idx_allocations_debt_cover.
- Index Only Scan on idx_repayments_active_cover.
- Zero heap fetches for both indexes.

The rewritten query did not show scans using these
two experimental indexes. Its improvement primarily
comes from query restructuring.

Both indexes are kept in db/indexes.sql. The faster
rewrite doesn't use them, but the API reads debts through
`v_debt_status` for one group at a time. That view uses the
same per-debt lookup as the original A2, which these
indexes make index-only.

`idx_allocations_debt_cover` replaces the baseline
`idx_allocations_debt (debt_id)`. Both start with
`debt_id`, so the planner always picks the covering one,
and keeping both only slows down every allocation insert.
`run_benchmark.sh` recreates the plain index for the
baseline runs.

Why the GROUP BY rewrite wins here, although the
`v_debt_status` comment prefers LATERAL: A2 reads every
debt in the database, so aggregating all allocations once
is cheaper than one index lookup per debt. For one group
(the API's case) only that group's debts are looked up, so
LATERAL is better there.
