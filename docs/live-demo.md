# Live demo with the TAs (§6)

Course spec `DB115-1_requirement.pdf` §6 (p.8), **12/16** (9:10–12:10 or 18:25–21:05, our slot is announced):

- The TAs have **already watched our video**, so this is **mostly Q&A**, not a presentation.
- They may ask us to **show live** anything they doubted in the video: bring a laptop that runs the system.
- They ask **why** we designed and built things this way (especially choices that look questionable), and **how we would
  extend** a feature.
- They may set a **challenge on the spot** about normalization vs performance, concurrency control, or indexes.
- The better we understand both the course topics and our own system, the higher the score.

The recorded video is a separate thing: [video-script.md](video-script.md).

## Before the slot (30 minutes ahead)

1. On the demo laptop: `docker compose up -d`, then `curl localhost:5173/api/health` → `{"postgres":"ok","mongo":"ok"}`.
2. Click through [demo-checklist.md](demo-checklist.md) once (about 10 minutes).
3. As `olivia@splitmate.test`, add a USD → TWD rate on the Operator page, so balances show a Net in TWD.
4. Open and leave open:
   - two browser windows side by side (normal + private), logged in as two users in the same group;
   - `http://localhost:5173/docs` (Swagger) for features without a form yet (edit, exchange, transfer);
   - two terminals in the repo folder (for the lock demo below);
   - the report PDF (ERD, data dictionary, lock timeline) and this file.
5. **Performance questions need the 1M-row data.** If the TAs want EXPLAIN on real volume, use the laptop that has the
   `splitmate_bench` database loaded (package A), or restore it beforehand (`db/backup/README.md`).
6. Do **not** open the ports to other machines (no need on one laptop); if you do, set `JWT_SECRET` and `SEED_DEMO=false`
   first (README, Security).

## Who answers what

| Topic | First answer | Backup |
|---|---|---|
| Data, analyses A1–A4, indexes, EXPLAIN, benchmark | A | C |
| Expenses, splits, repayments, balances, suggestions | B | C |
| Schema, normalization, rules R1–R11, concurrency, MongoDB, operator, transfers | C | B |
| Web app, client–server, two-window demo | D | C |

Answer in one or two sentences first, then offer to show it. Don't read from this page.

## "Show me": things to run live

All from the repo folder. `psql` below means `docker compose exec postgres psql -U splitmate -d splitmate`.

**A rule enforced by the database, not just the app (R1, totals must match).** The change is rolled back, nothing is saved:

```sql
BEGIN;
SET CONSTRAINTS ALL IMMEDIATE;
UPDATE expenses SET amount = amount + 1
WHERE expense_id = (SELECT min(expense_id) FROM expenses WHERE NOT is_deleted);
-- ERROR: expense …: amount=…, sum paid=…, sum owed=… (must all be equal)
ROLLBACK;
```

**Row locking: two transactions on the same debt.** Terminal 1 and terminal 2 both run `psql`:

```sql
-- terminal 1
BEGIN;
SELECT debt_id, amount FROM debt_items ORDER BY debt_id LIMIT 1 FOR UPDATE;
-- terminal 2: this now waits
BEGIN;
SELECT debt_id, amount FROM debt_items ORDER BY debt_id LIMIT 1 FOR UPDATE;
-- terminal 1: release; terminal 2 continues at once
COMMIT;
-- terminal 2
ROLLBACK;
```

This is the lock rule R6 takes before checking for over-payment (report 3.6, the timeline table).

**The same race in the web app:** both windows as the same debtor, **Fill payoff** → **Save payoff** in both at once;
one saves, the other gets "already settled…" ([demo-checklist.md](demo-checklist.md) step 9).

**Optimistic locking (edit conflict):** in `/docs`, `PUT /api/expenses/{id}` twice with the same `version`: 200, then
409 "Someone else changed this expense. Reload and try again."

**Which rules and indexes exist:**

```sql
\d expenses                 -- columns, CHECKs, foreign keys, triggers on the table
\di                         -- all indexes
\d+ v_member_balances       -- the balances view (decision D2)
```

**A query plan** (on the dev data it's small; for the 1M-row numbers use `splitmate_bench`):

```sql
EXPLAIN ANALYZE
SELECT user_id, currency, balance FROM v_member_balances
WHERE group_id = (SELECT group_id FROM groups LIMIT 1) AND balance <> 0;
```

A2 before/after on the benchmark data: `bash db/analysis/run_benchmark.sh` (needs `splitmate_bench`; takes a few
minutes, so prefer showing the saved plans in `db/analysis/benchmark/`).

**MongoDB analysis A5:**

```bash
docker compose exec -T mongo mongosh --quiet splitmate --eval "$(cat db/analysis/a5.js)"
```

**The tests:** `docker compose exec backend pytest tests/test_concurrency.py -v` (races with two real connections, a few
seconds).

## Likely questions

Short answers; the linked docs have the details.

### Normalization vs performance

| Question | Answer | Details |
|---|---|---|
| Why keep `expenses.amount` if it can be summed from payers or splits? | Lists and totals read one table. Rule R1, a trigger checked at commit, keeps it equal to both sums, so the redundancy can't drift | [decisions.md](decisions.md) D5 |
| Why compute debt status and balances in views instead of storing them? | Stored values can disagree with the records after an edit or a race. Views are always right; for one group they read few rows through indexes | [decisions.md](decisions.md) D2 |
| Which normal form are you in? Show a violation you removed | BCNF and 4NF. E.g. `split_method` moved from `expense_splits` to `expenses` (2NF: it depends on the expense only); payers and splits are two tables (4NF) | report 2.4 |
| Where would you denormalize if it got slow? | Cache per-member balances in a table updated by triggers, keeping the view as the check. Only if measurements show the view is the bottleneck | [performance.md](performance.md) |

### Concurrency and transactions

| Question | Answer | Details |
|---|---|---|
| What exactly happens when two people pay the same debt at once? | R6 locks the debt with `FOR UPDATE`; the second transaction waits, then sees the first payment and is refused | report 3.6, [concurrency.md](concurrency.md) |
| Why row locks and not SERIALIZABLE everywhere? | Locks cover the known check-then-write races exactly; SERIALIZABLE would make many unrelated requests fail and retry | [concurrency.md](concurrency.md) |
| How do you avoid deadlocks? | Locks are taken in a fixed order (debts by `debt_id`, expense before debt). A deadlock that still happens returns 409 "try again" | [concurrency.md](concurrency.md) |
| Someone is added to an expense while leaving the group: what happens? | Both lock the membership row (`FOR SHARE` vs update): one waits. Either the expense is saved and the leave is refused (balance not 0, R11), or the leave wins and the expense is refused (R3) | [rules.md](rules.md) R3, R11 |
| What's in one transaction? | One API request: the record, its child rows, and the audit log row. Multi-row rules are deferred triggers checked at commit | report 3.5 |

### Indexes and queries

| Question | Answer | Details |
|---|---|---|
| Why doesn't the rewritten A2 use your new index? | It aggregates every allocation once, where a full scan is cheapest. The index serves the per-group LATERAL query, 3.7 ms vs 2,470 ms | [performance.md](performance.md) |
| What is a covering index / a partial index here? | `repayment_allocations (debt_id) INCLUDE (repayment_id, applied_amount)` answers from the index alone; `repayments (repayment_id) WHERE NOT is_deleted` skips deleted rows | [performance.md](performance.md) |
| Postgres doesn't index foreign keys: which did you add and why? | The ones every page joins on: members by user, expenses by group and date, payers/splits by user, debts by expense | `db/indexes.sql` |
| Challenge: write a query on the spot | Start from the data dictionary (report 2.3) and the views `v_debt_status`, `v_member_balances`; test it in `psql` with `EXPLAIN ANALYZE` | report 2.3 |

### Design choices that may look odd

| Question | Answer | Details |
|---|---|---|
| Why can a group switch only from original to simplified? | Simplified mode doesn't keep per-debt records, so there's nothing to switch back to. Unpaid debts from before stay in the balances | [decisions.md](decisions.md) D2 |
| Why soft delete? | Past balances and the audit log stay explainable; a deleted record is still visible as deleted | [rules.md](rules.md) |
| Why can't someone leave with a non-zero balance? | After leaving they can't be on new records (R3), so they could never settle it | [decisions.md](decisions.md) D6 |
| Why MongoDB for the logs? | Append-only, high volume, fields that can grow, no joins with transactions | report 2.7 |
| Why does a rate change not change old records? | Records store the amounts people agreed on; rates only feed the estimated total in the base currency | [decisions.md](decisions.md) D4 |

### Extensions ("how would you add…")

| Question | Answer |
|---|---|
| Recurring expenses (rent every month) | A `recurring_expenses` table (template + schedule) and a job that inserts normal expenses; all rules apply unchanged |
| Invites that need approval | A `group_invites` table (pending/accepted); joining inserts the membership only on accept |
| Suggestions across currencies | Convert balances to the base currency with the stored rate, then run the same greedy matching; payments stay in one currency each |
| A new currency | Already an operator feature: add it on the Operator page (at most 2 decimals, matching the money columns) |
