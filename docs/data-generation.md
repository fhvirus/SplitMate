# Data Sources and Generation

## Real data

Historical daily exchange rates were obtained from the
European Central Bank (ECB) historical reference rate dataset.

Source:
https://www.ecb.europa.eu/stats/eurofxref/eurofxref-hist.zip

- Base currency: EUR
- Date range: 1999-01-04 to 2026-12-08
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

## MongoDB

The script db/seed/generate_mongo.py generated
100,000 synthetic activity_logs documents.

The documents simulate API requests, user activity,
HTTP status codes, request durations, and timestamps.

These logs are synthetic and do not represent actual
user behaviour or measured production latency.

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

The existing backend test suite is a regression check,
not dedicated automated coverage of the new generators.
