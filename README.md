# SplitMate

DB115-1 Final Project: a multi-currency group expense-splitting system (多幣別群組拆帳系統).

Users create or join groups and record shared expenses, repayments and currency exchanges. They then view who owes whom, either as **original debts** (原始債權) or as **simplified net balances** (簡化淨額).

> **Status (2026-12-09):** database, login/register, groups (create, join, leave, mode switch, history), expenses,
> repayments, balances, debts, settlement suggestions and "my records" work in the API, with tests. Transfers, operator
> features and exchanges are next; endpoints not built yet return **HTTP 501 `TODO: …`**.
> The web app has login and groups only so far. Full list: [TODO](#todo).

## Documentation

| I want to… | Read |
|---|---|
| **Install and start** the system | [Quick Start](#quick-start) below, then [Setup details](#7-setup-details) if something fails |
| **Use** the app (log in, groups, demo accounts) | [docs/user-guide.md](docs/user-guide.md) |
| Try the **API** by hand | http://localhost:5173/docs after starting ([how to log in there](docs/user-guide.md#try-the-api-in-the-browser)) |
| See the **database schema** (diagram) | [docs/schema-diagram.md](docs/schema-diagram.md) |
| See how the schema **differs from the revised proposal** | [docs/schema.md](docs/schema.md), [docs/proposal-mismatches.md](docs/proposal-mismatches.md) |
| Know **why** the schema changed after TA feedback | [docs/schema-changes.md](docs/schema-changes.md) |
| See every **business rule**, where it's enforced and its test | [docs/rules.md](docs/rules.md) |
| See **team decisions** made after the proposal (D1–D5) | [docs/decisions.md](docs/decisions.md) |
| **Transactions and concurrency** (locks, 409 on conflicts) | [docs/concurrency.md](docs/concurrency.md) |
| The **SQL of each feature** (for the report) | [docs/sql-features.md](docs/sql-features.md) |
| **Indexes and performance** | [docs/performance.md](docs/performance.md) |
| **Security** status | [TODO → Security](#security-audit-2026-12-08) |
| **Run the tests** / see them in the browser | [Quick Start](#quick-start) table (`pytest`, HTML report) |
| See **what's left to do** | [TODO](#todo) (code), [docs/requirements.md](docs/requirements.md) (course requirements, with spec page refs) |
| Write **backend SQL** safely | [Writing SQL in the backend](#writing-sql-in-the-backend-avoid-sql-injection) |

**This README:** [Requirements](#requirements) · [Quick Start](#quick-start) · [TODO](#todo) · [1. Tech stack](#1-tech-stack) · [2. Architecture](#2-architecture) · [3. Roles](#3-roles) · [4. Repository layout](#4-repository-layout) · [5. Data model](#5-data-model) · [6. API](#6-api-sketch) · [7. Setup details](#7-setup-details) · [8. Demo walkthrough](#8-demo-walkthrough)

## Requirements

| Tool | Version | Check |
|---|---|---|
| [Docker Desktop](https://www.docker.com/products/docker-desktop/) | any recent; **must be running** | `docker info` |
| Git | any | `git --version` |

Python and Node.js are **not** needed: the backend and frontend run in containers.
Free ports: `5173` (web app) and `5432` (Postgres). MongoDB and the API are only reachable inside Docker.

## Quick Start

```bash
git clone <this-repo-url> SplitMate
cd SplitMate
docker compose up -d      # first run builds 2 small images (~1–2 min)
```

Then:
1. Open **http://localhost:5173** and log in as **`demo@splitmate.test` / `demo1234`** (also `alice@`, `bob@`, `carol@splitmate.test`, same password; all four share "Demo group"), or register your own account.
2. API docs: **http://localhost:5173/docs**
3. Health check: `curl localhost:5173/api/health` → `{"postgres":"ok","mongo":"ok"}`

**Editing code:** `backend/` and `frontend/src/` are mounted into the containers. Saving a file
reloads the API (uvicorn `--reload`) or the page (Vite). Rebuild only after changing
`requirements.txt` or `package.json`: `docker compose up -d --build`.

| Task | Command |
|---|---|
| Logs | `docker compose logs -f backend` (or `frontend`, `postgres`) |
| Stop / start | `docker compose stop` / `docker compose up -d` |
| Reset the database (re-runs `db/*.sql`) | `docker compose down -v && docker compose up -d` |
| SQL shell | `docker compose exec postgres psql -U splitmate -d splitmate` |
| Tests (DB rules + API) | `docker compose exec backend pytest`. Uses its own fresh database; see [`docs/rules.md`](docs/rules.md) |
| Test report in the browser | `docker compose exec backend pytest --html=test-report.html --self-contained-html`, then open `backend/test-report.html` |

**Local configuration:** the defaults need no `.env`. To change a setting on your machine only,
create a `.env` in the repo root (git-ignored) with just the lines you need; `.env.example` lists them all.
The most common one is the Postgres port, when a local Postgres already uses 5432:

```bash
echo "PG_PORT=5433" > .env      # then: docker compose up -d
psql -h localhost -p 5433 -U splitmate splitmate   # password: splitmate
```

The backend always reaches Postgres inside Docker, so `PG_PORT` only changes the port published on your machine.

New to the app? See the [user guide](docs/user-guide.md). Problems? See [Setup details](#7-setup-details).

## Running tests

Tests use their own database, `splitmate_test` (rebuilt from `db/*.sql` each run, emptied before each test), so your data is safe. MongoDB is not needed.

```bash
docker compose exec backend pytest      # with the dev stack running (Quick Start)
# or outside Docker, with Postgres up (docker compose up -d postgres):
cd backend && source .venv/bin/activate && pip install -r requirements-dev.txt && pytest
```

Reading the result, e.g. `184 passed, 5 xfailed`:

| Symbol | Meaning | What to do |
|---|---|---|
| `.` passed | Works | Nothing |
| `x` xfailed | **Spec test** for an endpoint nobody has built yet | Nothing, until you build that endpoint |
| `F` failed | Something broke | Fix it before opening a pull request |
| `XPASS(strict)` | You built the endpoint and its spec test now passes 🎉 | Delete the `@spec` line above that test |

**Building an endpoint?** Its spec tests are in `backend/tests/test_spec_*.py`. The docstring at the top of each file is the **contract**: the URL, status codes and response shape the frontend will rely on. Make those tests pass, delete their `@spec` lines, and add a test or two of your own. Run a single file with `pytest tests/test_spec_expenses.py`.

GitHub runs the same tests on every push and pull request (`.github/workflows/test.yml`). **Don't merge a pull request with a red ❌.**

---

## TODO

**Deadlines:** code + report + video **12/14 (Mon) 23:59** · live demo **12/16 (Wed)** · peer feedback **12/30 (Wed) 08:00**. Every course requirement: [`docs/requirements.md`](docs/requirements.md).

**Who does what:** [docs/work-split.md](docs/work-split.md) (4 packages, milestones).

To claim an item, open a GitHub issue for it and assign yourself (keeps names out of the repo).

### Decisions (team)
- [ ] Keep `expenses.amount` (controlled redundancy) or drop it
- [ ] Exchange always needs 2 people (proposal said 「至多兩位」)
- [x] Leaving needs a zero balance in every currency (R11), D6
- [x] Block deleting an expense that already has repayments: kept (R8). See [`docs/decisions.md`](docs/decisions.md) D5
- [x] Members who left can't be added to new records: kept (R3), D5
- [x] Editing an expense that has repayments: only non-money fields (title, date, category, notes), D1
- [x] Balances come from unpaid debts (original mode, and pre-switch records in simplified mode), D2
- [x] Settlement suggestions per currency for now, D3

### Database (PostgreSQL)
- [x] Schema: 15 tables (`db/schema.sql`)
- [x] Consistency rules R1–R11 + tests (`db/constraints.sql`, `db/tests/`)
- [x] Revised proposal + ERD synced with schema
- [x] Reference data seed: 12 currencies, 12 categories (`db/seed/reference_data.sql`)
- [ ] Real ECB daily exchange rates (`db/seed/load_rates.py`)
- [ ] Data generator (`db/seed/`): realistic users/groups/expenses, ≥1M rows in `expenses`
  - Commit every ~10k expenses: the R1/R2 checks queue in memory until COMMIT (~9 per 4-person expense).
    Measured ~1.8 ms per expense through the triggers → ~30 min for 1M. Use `PG_MEM_LIMIT=2g` if Postgres exits with 137.
- [x] Baseline FK indexes (`db/indexes.sql`)
- [ ] Query-specific indexes + `EXPLAIN ANALYZE` before/after → `docs/performance.md`
- [ ] Optimize the slowest query (compare ≥2 SQL versions)
- [ ] Backup files: `pg_dump` + `mongodump` in `db/backup/`

### Tests
- [x] Test bench: `pytest` + throwaway DB + GitHub Actions (`backend/tests/`)
- [x] Tests for built parts: auth, groups, DB rules, concurrent repayments, 16 SQL rule tests
- [x] Spec tests (contracts) for every unbuilt endpoint, marked `@spec` (5 left: exchanges, transfer, operator)
- [ ] Manual frontend checklist before the demo (`docs/demo-checklist.md`)

### NoSQL (MongoDB)
- [ ] `activity_logs` collection design (page views, searches, actions)
- [x] Backend middleware writes one log per API request (`backend/app/logging_mw.py`)
- [ ] Richer events: searches, which group/expense was opened
- [ ] ≥1 analysis query on the logs

### Backend (FastAPI)
- [x] Scaffold: `docker-compose.yml`, `.env.example`, `backend/app/` (db pool, config, main)
- [x] Whole stack in Docker Compose with mounted source + hot reload, memory caps
- [x] Auth: register, login, change password, JWT, role check (user / operator)
- [x] Groups: list, create, detail, members
- [x] Groups: join, leave (+ demo seed: demo, alice, bob, carol in "Demo group")
- [x] Groups: switch settlement mode (one way, logged once), history (`audit_logs`, paged)
- [x] Tests: `docker compose exec backend pytest` (DB rule cases, API, settlement, concurrency); every rule mapped in `docs/rules.md`
- [x] Expenses: create / list / detail / edit (optimistic lock → 409, D1) / soft delete, debt generation (`routers/expenses.py`, `tests/test_expenses.py`)
- [x] Repayments: create with allocations (original) / plain (simplified), list, detail, edit (409), soft delete (`routers/repayments.py`, `tests/test_repayments.py`)
- [ ] Exchanges (simplified mode; D4: later)
- [x] Balances (per currency, D2) + debt list (`?status=open|unpaid|partial|settled`) + settlement suggestions (per currency, D3) (`routers/balances.py`, `tests/test_balances.py`)
- [x] Balance view for D2: `v_member_balances` (unpaid debts + simplified-mode records)
- [x] Base-currency total per member on `GET /balances` (latest stored rate, direct or inverse pair; null if no rate)
- [ ] Later (D3/D4): exchange endpoints; FX cross rates via EUR (`services/fx.py`); suggestions + visualization in base currency
- [ ] Cross-group debt transfer
- [x] My records across groups (`GET /me/records`, optional `group_id`)
- [ ] Operator: currencies, rates, categories, suspend users, reports
- [ ] Write `audit_logs` in the same transaction as each change (`services/audit.py`): groups, expenses and repayments do; exchanges, transfers and operator actions will
  - Fixed: `write_audit` now stores dates and Decimal amounts as strings, so `summary=body.model_dump()` is safe (audit 2026-12-08).
- [x] `services/settlement.py`: `compute_splits` (per-currency decimals, input checks → 422), `generate_debts` + tests
- [x] `services/settlement.py`: `suggest_repayments` (shares the greedy matching with `generate_debts`)

### Security (audit 2026-12-08)
- [ ] **Publish ports to this laptop only.** `docker-compose.yml` publishes Postgres (5432) and the web app (5173) on every network interface (`0.0.0.0`).
  On shared Wi-Fi (e.g. the live demo), anyone can run `psql -h <laptop-ip> -U splitmate` with the password `splitmate` from this README and read or change all data.
  Fix: `"127.0.0.1:${PG_PORT:-5432}:5432"` and `"127.0.0.1:${WEB_PORT:-5173}:5173"`. Only open 5173 to the network if other laptops must join the demo.
- [ ] **Set a real `JWT_SECRET` on the demo laptop.** The default `dev-only-secret-change-me` is public, so anyone who can reach the app can sign a login token for any user id (operators too).
  Fix: put `JWT_SECRET=<output of openssl rand -hex 32>` in `.env`. Changing it logs everyone out.
- [x] Passwords are limited to 72 **bytes** (bcrypt ignores the rest; 24 Chinese characters = 72 bytes), on register, password change and demo seed.
- [x] SQL injection: all queries use parameters (see "Writing SQL in the backend").

### Frontend (React)
- [x] Login / register
- [x] Group list + create; group page shows members
- [ ] Group page: records, balances, suggestions
- [ ] Forms: expense, repayment, exchange, transfer
- [ ] Operator pages
- [ ] Show "edited by someone else, reload" on 409

### Report, video, demo, feedback
Tracked point by point, with page references to the course spec, in [`docs/requirements.md`](docs/requirements.md).

### Minor (do if time allows)
- [ ] Ratio weights: reject more than 4 decimals (`schemas.Weight`, `decimal_places=4`). Today `1.23456` is stored
  rounded to `1.2346`; re-sending the original form then looks like a money edit (wrong 409 on an expense with repayments).
- [ ] Soft-deleting an expense doesn't lock its members' rows, so a leave at that exact moment can miss the
  change in balance (`shortcut:` note in `db/constraints.sql`, R11).

---

## 1. Tech stack

| Layer | Choice | Why |
|---|---|---|
| Relational DB | PostgreSQL 16 | CHECK constraints, deferred constraint triggers (for accounting consistency), `EXPLAIN ANALYZE` |
| NoSQL DB | MongoDB 7 | Behavior logs (page views, searches, API events) |
| Backend | Python 3.12 + FastAPI + `psycopg` 3 (raw SQL, **no ORM**) | The report requires the SQL for each feature, so we write it directly |
| Frontend | React + Vite | Separate client that calls the backend through a REST API |
| Infra | Docker Compose (Postgres, Mongo, backend, frontend) | TAs start everything with one command; only Docker needed |

## 2. Architecture

```
 ┌──────────────┐    HTTP/JSON (REST)    ┌──────────────────┐   SQL   ┌────────────┐
 │  Frontend    │ ─────────────────────▶ │  Backend         │ ──────▶ │ PostgreSQL │  transactions, accounts
 │  React+Vite  │ ◀───────────────────── │  FastAPI         │         └────────────┘
 │  (client ×N) │     JWT in header      │  (one server)    │  Mongo  ┌────────────┐
 └──────────────┘                        └──────────────────┘ ──────▶ │  MongoDB   │  behavior logs
                                                                      └────────────┘
```

- **Server side:** FastAPI, PostgreSQL and MongoDB.
- **Client side:** the React app. For the demo we open **two or more browser windows as different users** against the same backend to show data sync and concurrency control.
- There is one frontend for all roles. What a user can see and do depends on `role` after login.

## 3. Roles

| Role | Who | Can do |
|---|---|---|
| 一般使用者 (User) | Group members | Create/join/leave groups; add/edit/soft-delete expenses, repayments and exchanges; view balances and settlement suggestions; move debts across groups |
| 業務經營者 (Operator) | SplitMate staff | `TODO` Maintain currencies, exchange rates and categories; suspend users; view operating reports |
| 資料分析師 / 系統管理員 | Not system users | Query the DBs directly. Their analysis SQL goes in `docs/` |

## 4. Repository layout

```
SplitMate/
├── docker-compose.yml          # postgres, mongo, backend, frontend; loads db/*.sql on first start
├── .env.example                # optional overrides (copy to .env)
├── db/
│   ├── schema.sql              # CREATE TABLE ... (single source of truth)
│   ├── constraints.sql         # consistency triggers R1–R10 + views
│   ├── indexes.sql             # CREATE INDEX ... (benchmark in docs/performance.md)
│   ├── seed/                   # reference data (done), rates + generator (TODO)
│   ├── tests/                  # consistency_test.sql (DB rules; run through pytest)
│   └── backup/                 # pg_dump + mongodump for submission (TODO)
├── .github/workflows/test.yml # runs tests on every push / pull request
├── backend/
│   ├── Dockerfile              # dev image: deps only, source is mounted
│   ├── requirements.txt
│   ├── requirements-dev.txt    # + pytest, httpx, pytest-html (installed in the Docker image)
│   ├── scripts/schema_diagram.py  # prints docs/schema-diagram.md from the live DB
│   ├── tests/                  # pytest: DB rules (via consistency_test.sql), auth, groups, seed,
│   │                           #   settlement, expenses, repayments, concurrency;
│   │                           #   test_spec_*.py = contracts for unbuilt endpoints
│   └── app/
│       ├── main.py             # app, routers, DB-error → HTTP mapping, /api/health
│       ├── config.py           # settings from .env
│       ├── db.py               # Postgres pool (1 transaction per request) + Mongo client
│       ├── auth.py             # bcrypt, JWT, CurrentUser / Operator dependencies
│       ├── deps.py             # require_member(), todo()
│       ├── schemas.py          # request/response models (shown in /docs)
│       ├── logging_mw.py       # writes activity_logs to Mongo
│       ├── seed.py             # demo users + group (SEED_DEMO)
│       ├── routers/
│       │   ├── auth.py         # done
│       │   ├── reference.py    # done: currencies, categories
│       │   ├── groups.py       # list/create/detail/members/join/leave/mode switch/history
│       │   ├── expenses.py     # done ← copy this pattern (locking, 409, audit)
│       │   ├── repayments.py   # done
│       │   ├── exchanges.py    # TODO
│       │   ├── transfers.py    # TODO
│       │   ├── balances.py     # balances, debts, suggestions, /me/records
│       │   └── admin.py        # TODO (operator only)
│       └── services/
│           ├── audit.py        # write_audit() — done
│           ├── settlement.py   # compute_splits, generate_debts, suggest_repayments
│           └── fx.py           # latest_rate() — done
├── frontend/                   # React + Vite
│   ├── Dockerfile              # dev image: deps only, src/ is mounted
│   ├── vite.config.js          # proxies /api and /docs to the backend
│   └── src/
│       ├── api.js              # fetch wrapper, adds JWT, ApiError (409 = conflict)
│       ├── auth.jsx            # login state
│       └── pages/              # Login, Register, Groups done; GroupDetail, Admin partly TODO
└── docs/
    ├── schema.md               # how to see the schema; differences from the revised proposal
    ├── schema-diagram.md       # ER diagram (Mermaid), generated from the DB
    ├── schema-changes.md       # what changed since the proposal
    ├── decisions.md            # team decisions after the revised proposal (D1–D5)
    ├── proposal-mismatches.md  # where the repo differs from the revised proposal
    ├── user-guide.md           # first-time user guide: start, register, log in, groups
    ├── rules.md                # every business rule: where enforced, which test
    ├── requirements.md         # every course requirement, with spec page refs and status
    ├── sql-features.md         # ≥10 features with their SQL (report §4.2.3)
    ├── performance.md          # EXPLAIN ANALYZE before/after
    └── concurrency.md          # transactions and locks
```

### Writing SQL in the backend (avoid SQL injection)

All SQL is plain text passed to psycopg. User input **must** go in as parameters, never into the SQL string:

```python
conn.execute("SELECT * FROM users WHERE email = %s", (email,))          # OK: value sent separately
conn.execute(f"SELECT * FROM users WHERE email = '{email}'")            # NEVER: f-string / + / .format()
```

- Joining **constant** SQL pieces is fine (e.g. `GROUP_SELECT + "WHERE g.group_id = %s"`), as long as no user input is in them.
- A column or sort direction chosen by the user (e.g. `?sort=amount`): map it through a fixed dict of allowed values, or use `psycopg.sql.Identifier`.
- `LIKE` search: pass `"%" + q + "%"` as a parameter (that's safe); the user's `%` and `_` still act as wildcards, which is acceptable here.

## 5. Data model

### 5.1 Relational (PostgreSQL)

15 tables. Full definitions are in [`db/schema.sql`](db/schema.sql); **diagram:** [`docs/schema-diagram.md`](docs/schema-diagram.md). Differences from the revised proposal: [`docs/schema.md`](docs/schema.md). What changed since the first proposal, and why: [`docs/schema-changes.md`](docs/schema-changes.md).

| Group | Tables |
|---|---|
| Reference data (operator) | `currencies`, `exchange_rates`, `categories` |
| Accounts & groups | `users` (with `role`, `status`), `groups`, `group_members` |
| Expenses | `expenses`, `expense_payers`, `expense_splits`, `debt_items` |
| Settlement | `repayments`, `repayment_allocations`, `exchanges`, `debt_transfers` |
| History | `audit_logs` |

Derived (never stored): `v_debt_status` (unpaid / partial / settled) and `v_member_balances` (net per member per currency, decision D2).

**Accounting consistency** is enforced in the DB by triggers R1–R10 in [`db/constraints.sql`](db/constraints.sql). Check them with:

```bash
# builds a fresh test database, runs every DB rule case and the API tests
docker compose exec backend pytest
```

Progress is tracked in [TODO](#todo).

### 5.2 NoSQL (MongoDB)

Collection `activity_logs`, written by `backend/app/logging_mw.py`: one document per API request
`{user_id, method, path, route, query, status, duration_ms, at}`.
`TODO`: richer events (searches, opened records) and ≥1 analysis query (e.g. most-used features, active hours).

## 6. API sketch

All endpoints are under `/api`. Interactive docs are at `http://localhost:5173/docs` (proxied to the backend).
Money is sent and returned as **strings** (`"333.33"`) so no amount is ever rounded by floating point; numbers are accepted on input too.

| Method | Path | Description |
|---|---|---|
| GET | `/health` | Postgres + Mongo status |
| POST | `/auth/register`, `/auth/login` | Account |
| GET / PUT | `/auth/me`, `/auth/password` | Current user / change password |
| GET | `/currencies`, `/categories` | Reference data for forms |
| GET/POST | `/groups` | List my groups / create a group |
| GET | `/groups/{id}`, `/groups/{id}/members`, `/groups/{id}/history` | Group detail |
| POST/DELETE | `/groups/{id}/members/me` | Join / leave |
| PATCH | `/groups/{id}/settlement-mode` | Original → Simplified (one-way) |
| GET/POST | `/groups/{id}/expenses` | List / create expenses |
| GET/PUT/DELETE | `/expenses/{id}` | Detail / edit (send `version`) / soft delete |
| GET/POST | `/groups/{id}/repayments` | List / create repayments |
| GET/POST | `/groups/{id}/exchanges` | Simplified mode only |
| POST | `/transfers` | Move a debt from group A to group B |
| GET | `/groups/{id}/balances`, `/debts`, `/suggestions` | Balances, original-mode debts, who should pay whom |
| GET | `/me/records` | My records across groups |
| `*` | `/admin/...` | Operator features (role = operator) |

## 7. Setup details

Everything runs with Docker Compose (`docker-compose.yml`): `postgres`, `mongo`, `backend`, `frontend`.
Only the web app (`5173`) and Postgres (`5432`) are published; the browser reaches the API through
the Vite proxy (`/api`, `/docs`). On the first `docker compose up`, Postgres runs `db/schema.sql`,
`db/constraints.sql`, `db/indexes.sql` and `db/seed/reference_data.sql` in that order. Later starts reuse the existing data.

- **Demo data (for testing):** on startup the backend creates the users `demo@splitmate.test` / `demo1234`, plus `alice@`, `bob@` and `carol@splitmate.test` with the same password, and the group "Demo group" with all four as members, if they don't exist (`backend/app/seed.py`). It never changes existing rows, so restarting is safe.
  Turn it off with `SEED_DEMO=false` in `.env` (do this for the 1M-row data set and for a clean demo). Change the account with `DEMO_USER_NAME`, `DEMO_EMAIL`, `DEMO_PASSWORD`, then reset the database to apply. Outside Docker it is off unless `SEED_DEMO=true`.
- **No `.env` needed.** Copy `.env.example` to `.env` only to change a default (ports, passwords, memory).
- **Memory:** each container has a cap (Postgres 1 GB, Mongo 512 MB, backend 384 MB, frontend 512 MB). The stack uses ~300 MB when idle. For the 1M-row benchmark set `PG_MEM_LIMIT=2g` in `.env` if Postgres exits with code 137.
- **Schema changed / start over:** `docker compose down -v && docker compose up -d` (wipes all data, reruns the init files).
- **`Cannot connect to the Docker daemon`:** open Docker Desktop and wait until it says it's running.
- **Port 5432 or 5173 already in use** (e.g. a local Postgres): set `PG_PORT=5433` or `WEB_PORT=5174` in `.env`.
- **Code edits don't reload** (seen on Windows with the repo outside WSL2): set `WATCH_POLLING=1` in `.env`, then `docker compose up -d`.
- **Health check says `"mongo":"down"`:** the app still works; activity logging is skipped until Mongo is back.
- **Make someone an operator:** `docker compose exec postgres psql -U splitmate -d splitmate -c "UPDATE users SET role='operator' WHERE email='you@example.com'"`, then log in again.
- **Running the backend outside Docker** (optional): `cd backend && python3 -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt`, set `DATABASE_URL=postgresql://splitmate:splitmate@localhost:5432/splitmate` and `MONGO_URL` (publish Mongo's port first), then `uvicorn app.main:app --reload`. `npm run dev` in `frontend/` proxies to `localhost:8000`.
- `TODO`: `db/seed/generate.py` for the large demo data set.

### Restoring from backup

```bash
pg_restore -d "$DATABASE_URL" db/backup/splitmate.dump
mongorestore --uri "$MONGO_URL" db/backup/mongo/
```

## 8. Demo walkthrough

`TODO` Log in as two users in two browser windows, both add expenses to the same group, and show that balances stay consistent.
