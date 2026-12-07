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
| TODO | | | | |
