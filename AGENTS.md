# AGENTS.md: guide for AI coding agents (and new teammates)

Read this before changing code. The details live in the linked docs; this file gives the rules and where to look.
Humans: the [README](README.md) is the entry point.

## 1. Project in one paragraph

SplitMate is a multi-currency group expense-splitting app for the DB115-1 database course (final project).
Users record shared expenses, repayments and currency exchanges in groups, then see who owes whom.
A group has one of two **settlement modes**:
- **original:** every expense creates debts (`debt_items`), and repayments say which debts they pay (allocations);
- **simplified:** only net balances count.

A group can switch from original to simplified, never back.
The course grades the **database design** most: schema, consistency rules, transactions and concurrency, indexes and
performance, plus a NoSQL part. Keep the logic visible in SQL.

**Deadlines:** code + report + video Mon 12/14 23:59 · live demo Wed 12/16. Course requirements, with spec page references:
[docs/requirements.md](docs/requirements.md). Who owns what: [docs/work-split.md](docs/work-split.md).

## 2. Stack and layout

| Part | What | Where |
|---|---|---|
| DB | PostgreSQL 16. Schema, then rules (triggers and views), then indexes, then reference data, loaded in that order on first start | `db/schema.sql`, `db/constraints.sql`, `db/indexes.sql`, `db/seed/` |
| NoSQL | MongoDB `activity_logs`, one document per API request | `backend/app/logging_mw.py` |
| Backend | FastAPI + psycopg 3 (plain SQL, no ORM) + pydantic | `backend/app/` |
| Frontend | React + Vite; calls `/api` through the Vite proxy (same origin, no CORS) | `frontend/src/` |
| Tests | pytest on a throwaway DB `splitmate_test` | `backend/tests/`, `db/tests/consistency_test.sql` |
| Run | Docker Compose: whole stack, source mounted, hot reload | `docker-compose.yml` |

Backend modules:
- `routers/` holds one file per area: auth, groups, expenses, repayments, balances (with `/me/records`), exchanges,
  transfers, admin, reference.
- `services/` holds shared logic:
  - `settlement.py`: splitting, debt generation, suggestions;
  - `audit.py`: `write_audit`;
  - `fx.py`: `latest_rate`.
- `deps.py` has `require_member`, `currency_minor_unit` and `todo`.
- `schemas.py` has the request/response models.

## 3. Commands

```bash
docker compose up -d                                  # start everything (web: http://localhost:5173, API docs: /docs)
docker compose exec backend pytest                    # all tests (~40 s), never touches dev data
docker compose exec backend pytest tests/test_x.py -k name
docker compose down -v && docker compose up -d        # REQUIRED after editing db/*.sql: the dev DB loads it only on first start
docker compose exec postgres psql -U splitmate -d splitmate
docker compose exec backend python -m scripts.schema_diagram > docs/schema-diagram.md   # after schema changes
```

The test DB is rebuilt from `db/*.sql` on every run, so tests always see your SQL edits. The dev DB does not.

## 4. Rules for writing code

### Database is the source of truth
- **Every business rule is enforced in the DB** (constraints, triggers, views), and the backend checks again first only
  to give clearer messages. Rules R1–R11 are listed with their enforcement and tests in [docs/rules.md](docs/rules.md).
  A new rule goes in `db/constraints.sql`, then `docs/rules.md`, then a test.
- **Derived data is never stored:**
  - debt status comes from `v_debt_status`;
  - balances come from `v_member_balances` (decision D2).
- **Deferred constraint triggers** (R1 totals, R2 debts, R7 allocations, R9 transfers) run at COMMIT, so a record and
  its child rows can be inserted in any order within one transaction.

### Transactions and concurrency (see [docs/concurrency.md](docs/concurrency.md))
- **One request = one transaction** (`Conn` dependency, `db.get_conn`). It commits on success and rolls back on any
  exception. Never commit inside a router.
- **End write endpoints with `conn.execute("SET CONSTRAINTS ALL IMMEDIATE")`** before reading back the result, so rule
  errors surface as 422 with the rule's message. Code that is reused inside a larger transaction must switch back with
  `SET CONSTRAINTS ALL DEFERRED` (see `insert_repayment`).
- **Lock before you check.** Check-then-write races are the main bug class here.
  - Load a record you're about to edit with `FOR UPDATE` (`_load_for_write`).
  - Read the group mode with `group_mode(id)`, which takes `FOR SHARE`, when saving anything mode-dependent.
  - Membership checks inside triggers use `assert_member`, which takes `FOR SHARE`.
  - Lock several rows in a fixed order (by id) to avoid deadlocks.
- **Optimistic locking for edits:** the client sends `version`; if it doesn't match → 409 "Reload and try again".
- In Postgres, `UPDATE OF col` triggers fire even when the value didn't change. Return early when the checked columns
  are unchanged.
- Race tests in `tests/test_concurrency.py` use two real connections (`race()` helper). Add one for every new lock.

### API conventions
- **Status codes:**

  | Code | Meaning |
  |---|---|
  | 404 | Not found, or not a current member (never 403, so ids can't be probed). |
  | 422 | The input breaks a rule. DB `CheckViolation` and `SplitError` are mapped to it in `main.py`, keeping the rule's message. |
  | 409 | The record's current state blocks the change (stale version, has repayments, part of a transfer, deleted), a unique violation, or a deadlock ("try again"). |

  Always put a human-readable reason in `detail`. The frontend shows `detail` as the error message.
- **SQL:**
  - Always use parameters (`%s` / `%(name)s`); never put user input into SQL text.
  - Optional filters: `(%(x)s::uuid IS NULL OR col = %(x)s)`.
  - Only constant table names may be formatted into SQL.
- **Money:**
  - `Decimal` only, never float.
  - Check decimals per currency (`currencies.minor_unit`, `check_precision`).
  - Amounts go out as strings.
  - Limits in `schemas.py` match the DB column sizes, so oversized input gets 422, not 500.
- **Write `write_audit(...)` in the same transaction** for every create, update or delete in a group.
- **Deletes are soft** (`is_deleted`). Deleted records stay listed with `is_deleted: true`.
- **API shapes are contracts:** see the docstrings at the top of `backend/tests/test_spec_*.py`. Change the docstring
  when you change a shape, and tell the frontend owner.

### Tests (required for every change that has logic)
- Every new branch, rule, money calculation or lock gets a test that **fails when the code is broken**. Check this:
  remove the fix, see the test fail, restore it.
- **Fixtures** (`backend/tests/conftest.py`):
  - `client`, `db` (autocommit connection to the test DB);
  - `make_user()` returns a dict; `register("alice")` returns a `User` with `.id` and `.headers`;
  - `make_group(owner, **fields)` returns the group dict; `add_member(g, user)`;
  - `trio(mode=...)` gives alice, bob and carol in one group.
- **Spec tests:** `@spec` marks an endpoint that isn't built yet (an expected failure). When you build the endpoint,
  the test passes and fails the run (`XPASS(strict)`): delete its `@spec` line.
- To add a DB rule case, add an `expect_ok` / `expect_fail` call in `db/tests/consistency_test.sql`. Each one becomes a
  pytest test.
- GitHub Actions runs all tests on every push. Don't merge red.

### Frontend look
- **Fonts: use GitHub's system font stack, not an LLM's default.** No Inter, Roboto, Poppins, Space Grotesk, serif
  "display" fonts, or any web-font import (Google Fonts, `@font-face`, npm font packages). Keep what
  `frontend/src/styles.css` sets on `body`:
  - text: `-apple-system, BlinkMacSystemFont, "Segoe UI", "Noto Sans", Helvetica, Arial, "Noto Sans TC", sans-serif, "Apple Color Emoji", "Segoe UI Emoji"`
    (GitHub's stack, plus `Noto Sans TC` for Chinese);
  - code and numbers in tables: `ui-monospace, SFMono-Regular, "SF Mono", Menlo, Consolas, "Liberation Mono", monospace`.
- Components inherit the font (`font: inherit` on inputs and buttons); don't set `font-family` anywhere else.
- Plain, GitHub-like UI: the existing CSS variables in `styles.css`, no UI framework, no gradients or decorative styling.

### Keep it lean
- Take the smallest change that fully solves the task.
  - Reuse existing helpers: `require_member`, `currency_minor_unit`, `write_audit`, `_attach_*`, `insert_repayment`.
  - No new dependency for a few lines, no speculative options or layers.
- A known limit you accept gets a comment: `shortcut: <the limit>, <when to upgrade>`.
- Comment only the *why*.

## 5. Decisions already made (don't re-open without the team)

Full text: [docs/decisions.md](docs/decisions.md). Where the repo differs from the proposal:
[docs/proposal-mismatches.md](docs/proposal-mismatches.md).

| ID | Decision |
|---|---|
| D1 | An expense with live repayments: only the title, date, category and notes can change (money edits → 409) |
| D2 | Balances = unpaid debts (original mode, and pre-switch records) + raw simplified-mode records (`v_member_balances`) |
| D3 | Settlement suggestions are per currency (greedy matching, `services/settlement._match`) |
| D4 | Base-currency totals use the latest stored rate (direct or inverse pair). EUR cross rates and exchanges come later. |
| D5 | Keep R8 (can't delete an expense with repayments) and R3 (members who left can't be on new records); keep `expenses.amount` (R1); an exchange is always between 2 members |
| D6 / R11 | Leave only with a zero balance in every currency; in original mode, also no unpaid debts owed by or to you |

Other settled points:
- Original-mode repayments need **explicit allocations**. `GET /suggestions` returns `debt_ids`, oldest first, for the
  form to fill them; there is no hidden auto-allocation.
- Suggestions use `payer_id`/`payee_id`. Records use `type`, `record_id`, `record_date`.
- `GET /balances` returns `{base_currency, balances, totals, rate_date}`.

## 6. Current state (update this section when it changes)

- **Built and tested:**
  - auth;
  - groups (create, join, leave, switch, history, members);
  - expenses;
  - repayments (`insert_repayment()` is reusable);
  - balances, debts, suggestions, `/me/records`;
  - DB rules R1–R11 and the concurrency locks.
- **Built (data and performance):**
  - ECB rates loader, data generator (1M expenses), synthetic Mongo logs:
    [docs/data-generation.md](docs/data-generation.md);
  - analysis queries A1–A4 and the A2 index/rewrite benchmark: [docs/performance.md](docs/performance.md);
  - backups: made and restore-tested, committed once at final submission ([db/backup/README.md](db/backup/README.md)).
- **Not built** (stubs return 501 `TODO: …`):
  - transfers (`routers/transfers.py`; R9 is ready in the DB);
  - exchanges;
  - operator `/admin/*`.
- **Not started:**
  - MongoDB: richer events and the analysis query (A5);
  - most frontend pages.
- **Open list:** the README [TODO](README.md#todo).

## 7. Docs to update with code

| When you change… | Update |
|---|---|
| a business rule | `db/constraints.sql`, [docs/rules.md](docs/rules.md), a test |
| locking or a race | [docs/concurrency.md](docs/concurrency.md) (scenario table), a race test |
| the schema | `db/schema.sql`, [docs/schema.md](docs/schema.md), regenerate [docs/schema-diagram.md](docs/schema-diagram.md) |
| a team-level choice | [docs/decisions.md](docs/decisions.md) (next D-number, dated) |
| a feature's SQL (for the report) | [docs/sql-features.md](docs/sql-features.md) |
| an index or a slow query | [docs/performance.md](docs/performance.md) (EXPLAIN ANALYZE before/after) |
| something done or newly open | README TODO, [docs/requirements.md](docs/requirements.md) status |

## 8. Collaboration rules

- **Git:**
  - Work on a branch and open a PR into `main`. Keep PRs small, and run `pytest` before pushing.
  - Humans make the commits; agents prepare changes and suggest a commit message unless asked to commit.
  - Never force-push shared branches.
- **No personal data in the repo** (names, emails, student ids). Claim work through GitHub issues, not by writing names
  in files.
- **Secrets:**
  - The dev defaults (DB password `splitmate`, `dev-only-secret-change-me`) are public on purpose. Real values go in
    the git-ignored `.env`.
  - Ports are bound to `127.0.0.1`. Before opening them, set a real `JWT_SECRET`.
- **README install must work from a fresh clone of `main`;** the course deducts points if it fails. Re-test after
  changing Docker or `db/` files.
- **Before deleting or overwriting**, look at what's there. For example, `docker compose down -v` wipes the dev data;
  the demo users come back from the seed.
