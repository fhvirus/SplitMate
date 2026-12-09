# SplitMate

DB115-1 Final Project: a multi-currency group expense-splitting system (多幣別群組拆帳系統).

Users create or join groups and record shared expenses, repayments and currency exchanges. They then view who owes whom, either as **original debts** (原始債權) or as **simplified net balances** (簡化淨額).

> **Status:** skeleton. Database, login/register and groups (list, create) work end to end. Every other endpoint exists and returns **HTTP 501 `TODO: …`** describing what to build. See [TODO](#todo).

## Requirements

| Tool | Version | Check |
|---|---|---|
| [Docker Desktop](https://www.docker.com/products/docker-desktop/) | any recent; **must be running** | `docker info` |
| Python | 3.12+ | `python3 --version` |
| Node.js | 20+ | `node --version` |
| Git | any | `git --version` |

Free ports: `5432` (Postgres), `27017` (MongoDB), `8000` (API), `5173` (web app).

## Quick Start

```bash
git clone <this-repo-url> SplitMate
cd SplitMate

# 1. Databases (first start creates the schema and reference data)
cp .env.example .env
docker compose up -d

# 2. Backend server (keeps running in this terminal)
cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

```bash
# 3. Frontend server: open a NEW terminal tab (Cmd+T), go to the repo root,
#    and leave the backend server running in the first one
cd frontend
npm install
npm run dev
```

Then:
1. Open **http://localhost:5173**, register an account, and create a group.
2. API docs: **http://localhost:8000/docs**
3. Health check: `curl localhost:8000/api/health` → `{"postgres":"ok","mongo":"ok"}`

Problems? See [Setup details](#7-setup-details).

## Running tests

Needs Postgres running (`docker compose up -d postgres`). Tests use their own database, `splitmate_test`, so your data is safe.

```bash
cd backend
source .venv/bin/activate
pip install -r requirements-dev.txt     # once
pytest                                  # ~3 seconds
```

Reading the result, e.g. `27 passed, 23 xfailed`:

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

**Deadlines:** code + report + video **12/14 (Mon) 23:59** · live demo **12/16 (Wed)** · peer feedback **12/30 (Wed) 08:00**

**Who does what:** [docs/work-split.md](docs/work-split.md) (4 packages, milestones).

To claim an item, open a GitHub issue for it and assign yourself (keeps names out of the repo).

### Decisions (team)
Accepted 12/8 (already how the schema and spec tests behave):
- [x] Keep `expenses.amount` (controlled redundancy, kept consistent by rule R1)
- [x] An exchange always involves exactly 2 members
- [x] Concurrent edits: the later save gets HTTP 409 ("edited by someone else, reload")
- [x] An expense that already has repayments can't be deleted; delete the repayments first
- [x] Members who left can't be added to new records; their old records stay

Still open:
- [ ] Original / simplified: group modes (pick one, switch once) or two views of the same group?

### Database (PostgreSQL)
- [x] Schema: 15 tables (`db/schema.sql`)
- [x] Consistency rules R1–R10 + tests (`db/constraints.sql`, `db/tests/`)
- [x] Revised proposal + ERD synced with schema
- [x] Reference data seed: 12 currencies, 12 categories (`db/seed/reference_data.sql`)
- [ ] Real ECB daily exchange rates (`db/seed/load_rates.py`)
- [ ] Data generator (`db/seed/`): realistic users/groups/expenses, ≥1M rows in `expenses`
- [x] Baseline FK indexes (`db/indexes.sql`)
- [ ] Query-specific indexes + `EXPLAIN ANALYZE` before/after → `docs/performance.md`
- [ ] Optimize the slowest query (compare ≥2 SQL versions)
- [ ] Backup files: `pg_dump` + `mongodump` in `db/backup/`

### Tests
- [x] Test bench: `pytest` + throwaway DB + GitHub Actions (`backend/tests/`)
- [x] Tests for built parts: auth, groups, DB rules, concurrent repayments, 16 SQL rule tests
- [x] Spec tests (contracts) for every unbuilt endpoint: 23, marked `@spec`
- [ ] Manual frontend checklist before the demo (`docs/demo-checklist.md`)

### NoSQL (MongoDB)
- [ ] `activity_logs` collection design (page views, searches, actions)
- [x] Backend middleware writes one log per API request (`backend/app/logging_mw.py`)
- [ ] Richer events: searches, which group/expense was opened
- [ ] ≥1 analysis query on the logs

### Backend (FastAPI)
- [x] Scaffold: `docker-compose.yml`, `.env.example`, `backend/app/` (db pool, config, main)
- [x] Auth: register, login, change password, JWT, role check (user / operator)
- [x] Groups: list, create, detail, members
- [ ] Groups: join, leave, switch settlement mode, history
- [ ] Expenses: create / edit (optimistic lock → 409) / soft delete, debt generation
- [ ] Repayments with allocations (original mode); repayments + exchanges (simplified mode)
- [ ] Balances + settlement suggestions (both modes), FX estimate in base currency
- [ ] Cross-group debt transfer
- [ ] My records across groups
- [ ] Operator: currencies, rates, categories, suspend users, reports
- [ ] Write `audit_logs` in the same transaction as each change (`services/audit.py`; groups already do)
- [ ] `services/settlement.py`: `generate_debts`, `suggest_repayments` (`compute_splits` done)

### Frontend (React)
- [x] Login / register
- [x] Group list + create; group page shows members
- [ ] Group page: records, balances, suggestions
- [ ] Forms: expense, repayment, exchange, transfer
- [ ] Operator pages
- [ ] Show "edited by someone else, reload" on 409

### Report (≤20 pages, PDF on NTU COOL)
- [ ] Page 1: student IDs, names, group number, GitHub link, YouTube link
- [ ] System analysis: roles and features
- [ ] System design: ERD, schema, data dictionary, normalization, frontend, client-server, NoSQL
- [ ] ≥10 features with their SQL: ≥5 user/operator, ≥5 analysis (≥1 uses MongoDB) → `docs/sql-features.md`
- [ ] Data sources + row counts per table
- [ ] Index / optimization results
- [ ] Transactions and concurrency control
- [ ] Division of work + one reflection paragraph per member

### Video + demo
- [ ] 10–15 min video, uploaded to YouTube as unlisted. Real voices, not AI-sounding.
- [ ] Show ≥2 clients at once (data sync + concurrency)
- [ ] ≤100-word summary, 1 screenshot, slides PDF
- [ ] README install steps tested on a clean machine (TA install problems cost up to 10 points)
- [ ] Laptop ready for the 12/16 live demo; rehearse normalization / index / concurrency questions

### After the deadline
- [ ] Peer feedback by 12/30: ≥10 other groups (≥50 chars each), every teammate (≥20 chars each)

---

## 1. Tech stack

| Layer | Choice | Why |
|---|---|---|
| Relational DB | PostgreSQL 16 | CHECK constraints, deferred constraint triggers (for accounting consistency), `EXPLAIN ANALYZE` |
| NoSQL DB | MongoDB 7 | Behavior logs (page views, searches, API events) |
| Backend | Python 3.12 + FastAPI + `psycopg` 3 (raw SQL, **no ORM**) | The report requires the SQL for each feature, so we write it directly |
| Frontend | React + Vite | Separate client that calls the backend through a REST API |
| Infra | Docker Compose (Postgres + Mongo) | TAs can start both DBs with one command |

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
├── docker-compose.yml          # postgres + mongo; loads db/*.sql on first start
├── .env.example                # copy to .env
├── db/
│   ├── schema.sql              # CREATE TABLE ... (single source of truth)
│   ├── constraints.sql         # consistency triggers R1–R10 + views
│   ├── indexes.sql             # CREATE INDEX ... (benchmark in docs/performance.md)
│   ├── seed/                   # reference data (done), rates + generator (TODO)
│   ├── tests/                  # consistency_test.sql
│   └── backup/                 # pg_dump + mongodump for submission (TODO)
├── .github/workflows/test.yml # runs tests on every push / pull request
├── backend/
│   ├── requirements.txt
│   ├── requirements-dev.txt    # + pytest, httpx
│   ├── tests/                  # conftest (throwaway DB, helpers), test_*.py, test_spec_*.py
│   └── app/
│       ├── main.py             # app, CORS, routers, DB-error → HTTP mapping, /api/health
│       ├── config.py           # settings from .env
│       ├── db.py               # Postgres pool (1 transaction per request) + Mongo client
│       ├── auth.py             # bcrypt, JWT, CurrentUser / Operator dependencies
│       ├── deps.py             # require_member(), todo()
│       ├── schemas.py          # request/response models (shown in /docs)
│       ├── logging_mw.py       # writes activity_logs to Mongo
│       ├── routers/
│       │   ├── auth.py         # done
│       │   ├── reference.py    # done: currencies, categories
│       │   ├── groups.py       # list/create/detail/members done ← copy this pattern
│       │   ├── expenses.py     # TODO
│       │   ├── repayments.py   # TODO
│       │   ├── exchanges.py    # TODO
│       │   ├── transfers.py    # TODO
│       │   ├── balances.py     # TODO
│       │   └── admin.py        # TODO (operator only)
│       └── services/
│           ├── audit.py        # write_audit() — done
│           ├── settlement.py   # compute_splits done; generate_debts, suggest_repayments TODO
│           └── fx.py           # latest_rate() — done
├── frontend/                   # React + Vite
│   └── src/
│       ├── api.js              # fetch wrapper, adds JWT, ApiError (409 = conflict)
│       ├── auth.jsx            # login state
│       └── pages/              # Login, Register, Groups done; GroupDetail, Admin partly TODO
└── docs/
    ├── schema-changes.md       # what changed since the proposal
    ├── sql-features.md         # ≥10 features with their SQL (report §4.2.3)
    ├── performance.md          # EXPLAIN ANALYZE before/after
    └── concurrency.md          # transactions and locks
```

## 5. Data model

### 5.1 Relational (PostgreSQL)

15 tables. Full definitions are in [`db/schema.sql`](db/schema.sql). What changed since the proposal, and why, is in [`docs/schema-changes.md`](docs/schema-changes.md).

| Group | Tables |
|---|---|
| Reference data (operator) | `currencies`, `exchange_rates`, `categories` |
| Accounts & groups | `users` (with `role`, `status`), `groups`, `group_members` |
| Expenses | `expenses`, `expense_payers`, `expense_splits`, `debt_items` |
| Settlement | `repayments`, `repayment_allocations`, `exchanges`, `debt_transfers` |
| History | `audit_logs` |

Derived (never stored): `v_debt_status` (unpaid / partial / settled) and `v_member_balances` (net per member per currency).

**Accounting consistency** is enforced in the DB by triggers R1–R10 in [`db/constraints.sql`](db/constraints.sql). Check them with:

```bash
# on a fresh database (no users yet); every line should say PASS
docker compose exec -T postgres psql -U splitmate -d splitmate < db/tests/consistency_test.sql
```

Progress is tracked in [TODO](#todo).

### 5.2 NoSQL (MongoDB)

Collection `activity_logs`, written by `backend/app/logging_mw.py`: one document per API request
`{user_id, method, path, route, query, status, duration_ms, at}`.
`TODO`: richer events (searches, opened records) and ≥1 analysis query (e.g. most-used features, active hours).

## 6. API sketch

All endpoints are under `/api`. Interactive docs are at `http://localhost:8000/docs`.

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

Commands are in [Quick Start](#quick-start). On the first `docker compose up`, Postgres runs `db/schema.sql`, `db/constraints.sql`, `db/indexes.sql` and `db/seed/reference_data.sql` in that order (see `docker-compose.yml`). Later starts reuse the existing data.

- **Next sessions:** `docker compose up -d`, then `source backend/.venv/bin/activate` before `uvicorn`. No reinstall needed.
- **Schema changed / start over:** `docker compose down -v && docker compose up -d` (wipes all data, reruns the init files).
- **`Cannot connect to the Docker daemon`:** open Docker Desktop and wait until it says it's running.
- **Health check says `"mongo":"down"`:** the app still works; activity logging is skipped until Mongo is back.
- **Reset the database:** `docker compose down -v && docker compose up -d` (wipes all data, reruns the init files).
- **Make someone an operator:** `docker compose exec postgres psql -U splitmate -d splitmate -c "UPDATE users SET role='operator' WHERE email='you@example.com'"`, then log in again.
- **Port 5432 already in use** (a local Postgres): set `PG_PORT=5433` in `.env` and change the port in `DATABASE_URL` to match.
- `TODO`: `db/seed/generate.py` for the large demo data set.

### Restoring from backup

```bash
pg_restore -d "$DATABASE_URL" db/backup/splitmate.dump
mongorestore --uri "$MONGO_URL" db/backup/mongo/
```

## 8. Demo walkthrough

`TODO` Log in as two users in two browser windows, both add expenses to the same group, and show that balances stay consistent.
