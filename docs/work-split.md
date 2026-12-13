# Work split

4 packages, one per person. Each package owns different folders, so people rarely edit the same files.
Claim a package in the group chat; claim individual items by opening a GitHub issue and assigning yourself.

**Deadline:** code + report + video **12/14 (Mon) 23:59** · live demo **12/16**

| | Package | Starts | Owns |
|---|---|---|---|
| **A** | Data + performance | now, no dependencies | `db/seed/`, `db/indexes.sql`, `docs/performance.md` |
| **B** | Backend: money flows | now | `routers/expenses.py`, `routers/repayments.py`, `routers/balances.py`, `services/settlement.py` |
| **C** | Backend: groups, exchanges, transfers, operator, NoSQL | now | `routers/groups.py`, `exchanges.py`, `transfers.py`, `admin.py`, `logging_mw.py` |
| **D** | Frontend + video | now (build against the spec contracts) | `frontend/` |

Everyone also writes their own report sections and a reflection paragraph.

---

## A — Data + performance

The report needs real data where possible, ≥10k rows in at least one table, and index benchmarks on a large data set.

- [x] `db/seed/load_rates.py`: real ECB daily history (`eurofxref-hist.csv`, EUR base) → `exchange_rates`
- [x] `db/seed/generate.py`: realistic data, **≥1M `expenses`**
  - ~10k users, ~20k groups (trips, flatmates, friends), members, expenses with payers/splits/debts, repayments with allocations, exchanges, audit logs
  - Reuse `compute_splits` / `generate_debts` from `backend/app/services/settlement.py` so the data obeys the DB rules
  - Bulk load with `COPY`; for speed, disable user triggers during the load, then run the consistency checks once at the end
- [x] Mongo `activity_logs`: ~100k realistic documents (agree on the shape with C)
- [x] 4 PostgreSQL analysis queries (A1–A4) with real decision value → `docs/sql-features.md`
  - ideas: busiest categories per currency, groups with long-unpaid debts, average time to repay, cross-currency usage by month
- [x] Index experiments: `EXPLAIN (ANALYZE, BUFFERS)` before/after, ≥2 versions of the slowest query → `docs/performance.md`
- [ ] 12/13: `pg_dump` + `mongodump` into `db/backup/` (made and restore-tested; commit for final submission)

**Report:** data sources and row counts per table; index and optimization results.

## B — Backend: money flows

Your spec tests: `backend/tests/test_spec_expenses.py`, `test_spec_repayments.py`, `test_settlement_unit.py`.
The docstring at the top of each file is the contract (URLs, status codes, response shapes). Make them pass, then delete `@spec`.

- [x] `services/settlement.py` → `generate_debts`
- [x] Expenses: create, list, get, edit with `version` (stale → 409), soft delete
- [x] `GET /groups/{id}/debts` from `v_debt_status`
- [x] Repayments: create / edit / delete, with explicit allocations (as the spec test requires).
      Instead of auto-allocating, `GET /suggestions` returns `debt_ids` (oldest first) per payer → payee,
      so the form can fill the allocations without the user picking debts
- [x] Reusable repayment insert: `insert_repayment()` in `routers/repayments.py` (takes `transfer_id`)
- [x] Balances (+ total in base currency via `services/fx.py`) and settlement suggestions

**Report:** transactions and concurrency control (`docs/concurrency.md`), including the two-window demo script.

## C — Groups, exchanges, transfers, operator, NoSQL

Your spec tests: `backend/tests/test_spec_groups.py`, `test_spec_other.py`.

- [x] Groups: join, leave, switch to simplified, history (built with package B, on `feature/backend-core`)
- [x] Exchanges: create, list, delete
- [x] Transfers: one transaction, repayment in source group + expense in target group (uses B's repayment function)
- [x] `GET /me/records`: my records across groups, or in one group
- [x] Operator (`/admin/...`): currencies, rates, categories, list/suspend users, overview report
- [x] Mongo: analysis query A5 (`db/analysis/a5.js`)
- [ ] Optional: richer Mongo events (search terms, which group/expense was opened)

**Report:** NoSQL section, operator features, the 5 user/operator features in `docs/sql-features.md`.

## D — Frontend + video

Build against the contracts in the spec test docstrings; you don't need to wait for the backend. Until an endpoint works, show sample data shaped like the contract.

- [x] Group page: expenses, balances, debts (original mode), suggestions, history
- [x] Forms: expense (equal / ratio / exact), repayment
- [ ] Forms: exchange, transfer; edit forms for expenses and repayments
- [x] Join a group by ID; "switch to simplified" button with a confirmation (it's one-way)
- [x] Operator pages
- [x] On HTTP 409: show the response's `detail` (e.g. "This expense has repayments"); the stale-edit case needs the edit forms
- [x] `docs/demo-checklist.md`: 10–15 clicks to check by hand before the demo
- [ ] 12/12: record the video (10–15 min, real voices), slides PDF, 100-word summary, 1 screenshot

**Report:** frontend and client-server architecture.

---

## Shared

- [x] Team decisions on `expenses.amount`, 2-member exchanges, concurrent edits, deleting paid expenses, members who left (accepted 12/8, see README)
- [ ] Still open: original/simplified as group modes or two views of the same group?
- [ ] Coordinator: merge pull requests daily, assemble the report (LaTeX), add backend + frontend to Docker on 12/12
- [ ] 12/13: someone runs Quick Start on a clean laptop and fixes what breaks
- [ ] Everyone: reflection paragraph, a speaking part in the video, peer feedback by 12/30

## Timeline

| Date | Milestone |
|---|---|
| 12/8 | Decisions made; packages claimed; everyone has run Quick Start + `pytest` |
| 12/9 | B's reusable repayment function merged |
| 12/10 | All backend endpoints pass their spec tests; A's 1M-row data set loads |
| 12/11 | Frontend uses the real endpoints; end-to-end run with 2 browser windows. Decide whether to hide original mode (fallback) |
| 12/12 | Report draft; record video; Docker for backend + frontend |
| 12/13 | Clean-laptop install test; backups; fix list |
| 12/14 | Submit by 23:59 |

## How to work

1. `git switch main && git pull`, then `git switch -c <short-name>` (e.g. `expenses-endpoint`)
2. Build, run `pytest`, open a pull request into `main`
3. Small PRs, merged daily. **Don't merge a red ❌.**
