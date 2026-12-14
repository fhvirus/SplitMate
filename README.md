# SplitMate

DB115-1 Final Project: a multi-currency group expense-splitting system (多幣別群組拆帳系統).

Users create or join groups and record shared expenses, repayments and currency exchanges. They then view who owes whom, either as **original debts** (原始債權) or as **simplified net balances** (簡化淨額).

**Report:** PDF on NTU COOL (第 24 組) · **Demo video:** https://youtu.be/gj9g5XBaqSI · **Repo:** https://github.com/fhvirus/SplitMate

## For TAs and reviewers

Only [Docker](https://www.docker.com/products/docker-desktop/) is needed (it must be running). Ports `5173` and `5432` must be free.

```bash
git clone https://github.com/fhvirus/SplitMate.git && cd SplitMate
docker compose up -d                 # first run builds 2 images, ~1–2 min
curl localhost:5173/api/health       # → {"postgres":"ok","mongo":"ok"}
```

Open **http://localhost:5173**. Every demo account uses the password **`demo1234`**:

| Account | Role |
|---|---|
| `alice@`, `bob@`, `carol@`, `demo@splitmate.test` | 一般使用者; all four share "Demo group" |
| `olivia@splitmate.test` | 業務經營者 (Operator); click **Operator** after logging in |

**A 10-minute tour**, each step with what you should see: [docs/demo-checklist.md](docs/demo-checklist.md).
To see two clients at once (data sync and concurrency control), log in as alice in a normal window and as bob in a
private window: [Concurrency](docs/demo-checklist.md#concurrency-two-windows-at-once).
Editing a record, exchanges and cross-group transfers have no web form; use the API page **http://localhost:5173/docs**
([how to log in there](docs/user-guide.md#try-the-api-in-the-browser)), as the report §2.5 says.

**Where each part of the report is in the repo**

| Report | Files |
|---|---|
| Schema, ER diagram, data dictionary | [db/schema.sql](db/schema.sql), [docs/schema-diagram.md](docs/schema-diagram.md) |
| Integrity rules R1–R11 (triggers) | [db/constraints.sql](db/constraints.sql), [docs/rules.md](docs/rules.md) |
| NoSQL (MongoDB activity log) | [backend/app/logging_mw.py](backend/app/logging_mw.py) |
| Data sources and generation | [db/seed/](db/seed/), [docs/data-generation.md](docs/data-generation.md) |
| SQL of each feature, analyses A1–A5 | [docs/sql-features.md](docs/sql-features.md), [db/analysis/](db/analysis/) |
| Indexes and the A2 optimization | [db/indexes.sql](db/indexes.sql), [docs/performance.md](docs/performance.md), [db/analysis/benchmark/](db/analysis/benchmark/) |
| Transactions and concurrency | [docs/concurrency.md](docs/concurrency.md), [backend/tests/test_concurrency.py](backend/tests/test_concurrency.py) |
| Database backup (1M expenses) | [db/backup/](db/backup/README.md); restore: [Restoring from backup](#restoring-from-backup) |

Run every test (DB rules, API, races between two connections): `docker compose exec backend pytest`.

## Contents

- [For TAs and reviewers](#for-tas-and-reviewers)
- [Known limitations](#known-limitations)
- [Documentation](#documentation): which document answers which question
- Getting started
  - [Requirements](#requirements): what to install
  - [Quick Start](#quick-start): start the system, everyday commands
  - [Running tests](#running-tests)
- How the system is built
  - [1. Tech stack](#1-tech-stack)
  - [2. Architecture](#2-architecture)
  - [3. Roles](#3-roles)
  - [4. Repository layout](#4-repository-layout), including [writing SQL safely](#writing-sql-in-the-backend-avoid-sql-injection)
  - [5. Data model](#5-data-model)
  - [6. API](#6-api-sketch)
  - [7. Setup details](#7-setup-details): when the Quick Start fails
  - [8. Demo walkthrough](#8-demo-walkthrough)

---

## Known limitations

- No web form yet for editing records, exchanges, transfers or "my records" across groups: they work through the API
  (`/docs`). After a rejected save (e.g. a payoff that lost a race), reload the page to see the current data.
- Settlement suggestions are per currency, not converted to the base currency (decision D3).
- Generated exchanges (`db/seed/generate.py`) use a random EUR→USD rate of 1.00–1.20, not the ECB rate of that day.
- The backup in `db/backup/` was made on a slightly older schema ([details](db/backup/README.md#schema-version)).
- MongoDB stores one document per API request; it does not record search terms or which record was opened.
- Demo defaults are for one laptop only: the ports listen on `127.0.0.1`. Before opening them to other machines,
  set `JWT_SECRET=$(openssl rand -hex 32)` and `SEED_DEMO=false` in `.env` (the default secret and the demo
  password are public).

---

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
| See **team decisions** made after the proposal (D1–D6) | [docs/decisions.md](docs/decisions.md) |
| **Transactions and concurrency** (locks, 409 on conflicts) | [docs/concurrency.md](docs/concurrency.md) |
| The **SQL of each feature** (for the report) | [docs/sql-features.md](docs/sql-features.md) |
| **Indexes and performance** | [docs/performance.md](docs/performance.md) |
| **Security** status | [Known limitations](#known-limitations) |
| **Run the tests** / see them in the browser | [Running tests](#running-tests) |
| Work on the code with an **AI agent** (or as a new teammate): rules, commands, decisions | [AGENTS.md](AGENTS.md) |
| Write **backend SQL** safely | [Writing SQL in the backend](#writing-sql-in-the-backend-avoid-sql-injection) |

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
   Operator (業務經營者) pages: log in as **`olivia@splitmate.test` / `demo1234`** and click **Operator**.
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

Reading the result, e.g. `186 passed, 5 xfailed`:

| Symbol | Meaning | What to do |
|---|---|---|
| `.` passed | Works | Nothing |
| `x` xfailed | **Spec test** for an endpoint nobody has built yet | Nothing, until you build that endpoint |
| `F` failed | Something broke | Fix it before opening a pull request |
| `XPASS(strict)` | You built the endpoint and its spec test now passes 🎉 | Delete the `@spec` line above that test |

**Building an endpoint?** Its spec tests are in `backend/tests/test_spec_*.py`. The docstring at the top of each file is the **contract**: the URL, status codes and response shape the frontend will rely on. Make those tests pass, delete their `@spec` lines, and add a test or two of your own. Run a single file with `pytest tests/test_spec_expenses.py`.

GitHub runs the same tests on every push and pull request (`.github/workflows/test.yml`). **Don't merge a pull request with a red ❌.**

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
| 業務經營者 (Operator) | SplitMate staff | Maintain currencies, exchange rates and categories; suspend users; view operating reports |
| 資料分析師 / 系統管理員 | Not system users | Query the DBs directly. Their analysis SQL goes in `docs/` |

## 4. Repository layout

```
SplitMate/
├── docker-compose.yml          # postgres, mongo, backend, frontend; loads db/*.sql on first start
├── .env.example                # optional overrides (copy to .env)
├── db/
│   ├── schema.sql              # CREATE TABLE ... (single source of truth)
│   ├── constraints.sql         # consistency triggers R1–R11 + views
│   ├── indexes.sql             # CREATE INDEX ... (benchmark in docs/performance.md)
│   ├── seed/                   # reference data, ECB rates loader, 1M-row data generator
│   ├── analysis/               # analysis queries A1–A4 (.sql), A5 (.js, MongoDB), run_benchmark.sh, benchmark/
│   ├── tests/                  # consistency_test.sql (DB rules; run through pytest)
│   └── backup/                 # pg_dump + mongodump of the 1M-row data (1M-row data set; see its README)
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
│       ├── deps.py             # require_member(), currency_minor_unit()
│       ├── schemas.py          # request/response models (shown in /docs)
│       ├── logging_mw.py       # writes activity_logs to Mongo
│       ├── seed.py             # demo users + group (SEED_DEMO)
│       ├── routers/
│       │   ├── auth.py         # done
│       │   ├── reference.py    # done: currencies, categories
│       │   ├── groups.py       # list/create/detail/members/join/leave/mode switch/history
│       │   ├── expenses.py     # done ← copy this pattern (locking, 409, audit)
│       │   ├── repayments.py   # done
│       │   ├── exchanges.py
│       │   ├── transfers.py
│       │   ├── balances.py     # balances, debts, suggestions, /me/records
│       │   └── admin.py        # operator only
│       └── services/
│           ├── audit.py        # write_audit() — done
│           ├── settlement.py   # compute_splits, generate_debts, suggest_repayments
│           └── fx.py           # latest_rate() — done
├── frontend/                   # React + Vite
│   ├── Dockerfile              # dev image: deps only, src/ is mounted
│   ├── vite.config.js          # proxies /api and /docs to the backend
│   └── src/
│       ├── api.js              # fetch wrapper, adds JWT, ApiError (message = server detail)
│       ├── auth.jsx            # login state
│       └── pages/              # Login, Register, Groups, GroupDetail, GroupHistory, Admin
└── docs/
    ├── schema.md               # how to see the schema; differences from the revised proposal
    ├── schema-diagram.md       # ER diagram (Mermaid), generated from the DB
    ├── schema-changes.md       # what changed since the proposal
    ├── decisions.md            # team decisions after the revised proposal (D1–D6)
    ├── proposal-mismatches.md  # where the repo differs from the revised proposal
    ├── user-guide.md           # first-time user guide: start, register, log in, groups
    ├── rules.md                # every business rule: where enforced, which test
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

**Accounting consistency** is enforced in the DB by triggers R1–R11 in [`db/constraints.sql`](db/constraints.sql). Check them with:

```bash
# builds a fresh test database, runs every DB rule case and the API tests
docker compose exec backend pytest
```

### 5.2 NoSQL (MongoDB)

Collection `activity_logs`, written by `backend/app/logging_mw.py`: one document per API request
`{user_id, method, path, route, query, status, duration_ms, at}`.
Analysis A5 ([db/analysis/a5.js](db/analysis/a5.js), [docs/sql-features.md](docs/sql-features.md#a5-mongodb-feature-usage-speed-and-busy-hours)): most-used features, their speed, and busy hours.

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

- **Demo data (for testing):** on startup the backend creates the users `demo@splitmate.test` / `demo1234`, plus `alice@`, `bob@` and `carol@splitmate.test` with the same password, the group "Demo group" with all four as members, and the operator `olivia@splitmate.test` (same password, in no group), if they don't exist (`backend/app/seed.py`). It never changes existing rows, so restarting is safe.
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
- **Large data set (1M expenses):** restore the backup (below), or generate it: [docs/data-generation.md](docs/data-generation.md#reproduce).

### Restoring from backup

The backup is the 1M-expense benchmark data set. It restores into its own databases, `splitmate_bench` in both
Postgres and MongoDB, so your dev data is untouched (~1 min). The files are in `db/backup/`; the Postgres dump was made
on a slightly older schema, see [db/backup/README.md](db/backup/README.md#schema-version).

```bash
docker compose exec postgres createdb -U splitmate splitmate_bench
cat db/backup/splitmate.dump.part-* | docker compose exec -T postgres pg_restore -U splitmate -d splitmate_bench --no-owner
docker compose exec postgres psql -U splitmate -d splitmate_bench -c 'VACUUM ANALYZE'   # ~1 min; without it A2 takes 10+ min
docker compose exec -T mongo mongorestore --drop --archive --gzip < db/backup/mongo.archive.gz
```

Then look at the data with `docker compose exec postgres psql -U splitmate -d splitmate_bench`; the app keeps using
the small `splitmate` database. To restore again, first run `docker compose exec postgres dropdb -U splitmate splitmate_bench`.
How the backup is made, and rebuilt after a schema change: [db/backup/README.md](db/backup/README.md#making-the-final-backup).

## 8. Demo walkthrough

Click through [docs/demo-checklist.md](docs/demo-checklist.md) (about 10 minutes; each step says what you should see).
For two clients at once, follow its [Concurrency](docs/demo-checklist.md#concurrency-two-windows-at-once) part or the
[demo script](docs/concurrency.md#demo-script-2-clients) in docs/concurrency.md.
