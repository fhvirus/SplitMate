# Data Sources and Generation

## Reproduce

**Exact data set:** restore the backup ([db/backup/README.md](../db/backup/README.md#restoring)). This is the data
behind every number in this file and in [performance.md](performance.md).

**Fresh data set** (same shape, different rows): run these from the repo root with the stack up. Set
`PG_MEM_LIMIT=2g` in `.env` first if Postgres gets killed (exit code 137).

```bash
# 1. An empty database with the repo's schema, rules, indexes and reference data
docker compose exec postgres createdb -U splitmate splitmate_bench
for f in 01_schema 02_constraints 03_indexes 04_reference_data; do
  docker compose exec -T postgres psql -U splitmate -d splitmate_bench -v ON_ERROR_STOP=1 -q -f /docker-entrypoint-initdb.d/$f.sql
done

# 2. Real ECB rates (db/seed/out/ is git-ignored)
mkdir -p db/seed/out
curl -L -o db/seed/out/eurofxref-hist.zip https://www.ecb.europa.eu/stats/eurofxref/eurofxref-hist.zip
unzip -o db/seed/out/eurofxref-hist.zip -d db/seed/out

# 3. Load and generate. The scripts run in the backend container (they import app.services).
BENCH="-e DATABASE_URL=postgresql://splitmate:splitmate@postgres:5432/splitmate_bench"
docker compose exec $BENCH backend python /db/seed/load_rates.py
docker compose exec $BENCH backend python /db/seed/generate.py \
  --users 10000 --groups 20000 --expenses 1000000 --batch-size 10000 --fast
docker compose exec $BENCH backend python /db/seed/generate_mongo.py   # MongoDB db: splitmate_bench
```

Why a fresh run differs from the backup:
- The random generator is seeded (42), but group ids are random UUIDs.
- The batch size changes the order of random draws. The original run's batch size was not recorded.
- Dates are counted back from the day you run it (`date.today()`, two years). Queries with `CURRENT_DATE`, such as A2,
  see a different window.
- The ECB file grows by one row per business day.

## Real data

Historical daily exchange rates were obtained from the
European Central Bank (ECB) historical reference rate dataset.

Source:
https://www.ecb.europa.eu/stats/eurofxref/eurofxref-hist.zip

- Base currency: EUR
- Date range: 1999-01-04 to 2026-12-08 (when the backup was made)
- Total exchange rates: 68,332
- Loader: db/seed/load_rates.py

TWD is not available in the ECB dataset and was not fabricated.

Currencies and categories are initialized through
db/seed/reference_data.sql.

## Synthetic data

Transaction data was generated using db/seed/generate.py.

The generator simulates travel groups, flatmates, friends,
and family expenses.

Generated records include:

- Users and group memberships
- Single-payer and multiple-payer expenses
- Equal, ratio, and exact splitting methods
- Original and simplified settlement modes
- Debt items and repayments
- Repayment allocations
- Currency exchanges
- Audit logs

The generator reuses compute_splits and generate_debts
from the backend settlement service.

PostgreSQL COPY is used for bulk loading.
Fast mode temporarily disables six deferred consistency
triggers and validates each batch before committing.
The remaining database constraints stay active.

## PostgreSQL row counts

| Table | Rows |
|---|---:|
| audit_logs | 1,845,387 |
| categories | 12 |
| currencies | 12 |
| debt_items | 2,087,852 |
| debt_transfers | 0 |
| exchange_rates | 68,332 |
| exchanges | 24,134 |
| expense_payers | 1,249,376 |
| expense_splits | 3,989,603 |
| expenses | 1,000,000 |
| group_members | 79,823 |
| groups | 20,000 |
| repayment_allocations | 731,045 |
| repayments | 821,253 |
| users | 10,000 |
| Total | 11,926,829 |

Debt transfers are supported by the schema but were not
generated in this benchmark dataset.

Known limits (TODO in the README):
- Exchanges are always EUR→USD, at a random rate of 1.00–1.20, not the ECB rate of that day.

## MongoDB

The script db/seed/generate_mongo.py generated
100,000 synthetic activity_logs documents.

The documents simulate API requests, user activity,
HTTP status codes, request durations, and timestamps.

These logs are synthetic and do not represent actual
user behaviour or measured production latency.

Request times follow a daily pattern in Taipei time (few at night, a lunch
bump and an evening peak; `HOUR_WEIGHTS` in the script), so the "at what hours"
part of analysis A5 has a shape. Data generated before 2026-12-13 had evenly
spread hours: rerun the script to get the pattern.

Analysis A5 (MongoDB aggregation): `db/analysis/a5.js`, documented in
[sql-features.md](sql-features.md#a5-mongodb-feature-usage-speed-and-busy-hours).

## Data validation

| Validation | Result |
|---|---:|
| Expenses with inconsistent payer or split totals | 0 |
| Original-mode repayments with inconsistent allocations | 0 |
| Disabled database triggers | 0 |

The large dataset is stored in the separate splitmate_bench
database to avoid interfering with development data.

Performance results are documented in performance.md.
Analysis queries are documented in sql-features.md.

## Final verification

- All 1,000,000 expenses passed check_expense.
- Invalid expense totals: 0.
- Invalid original-mode repayment totals: 0.
- Disabled triggers: 0.
- Existing backend tests: 186 passed, 5 expected failures.
- Unexpected test failures: 0.

`backend/tests/test_generate.py` runs generate.py small
(200 expenses) with every rule trigger on, so generated data
that breaks R1/R2/R7 fails the test suite. Fast mode and the
Mongo and rates scripts have no automated test.
