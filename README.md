# SplitMate

DB115-1 Final Project: a multi-currency group expense-splitting system (多幣別群組拆帳系統).

Users create or join groups and record shared expenses, repayments and currency exchanges. They then view who owes whom, either as **original debts** (原始債權) or as **simplified net balances** (簡化淨額).

> **Status:** skeleton. Sections marked `TODO` are not implemented yet.

---

## TODO

**Deadlines:** code + report + video **12/14 (Mon) 23:59** · live demo **12/16 (Wed)** · peer feedback **12/30 (Wed) 08:00**

Put your name after an item when you take it, e.g. `- [ ] Data generator (@name)`.

### Decisions (team)
- [ ] Keep `expenses.amount` (controlled redundancy) or drop it
- [ ] Exchange always needs 2 people (proposal said 「至多兩位」)
- [ ] Block deleting an expense that already has repayments
- [ ] Members who left can't be added to new records

### Database (PostgreSQL)
- [x] Schema: 15 tables (`db/schema.sql`)
- [x] Consistency rules R1–R10 + tests (`db/constraints.sql`, `db/tests/`)
- [x] Revised proposal + ERD synced with schema
- [ ] Real reference data: ISO 4217 currencies, ECB daily exchange rates
- [ ] Data generator (`db/seed/`): realistic users/groups/expenses, ≥1M rows in `expenses`
- [ ] Indexes (`db/indexes.sql`) + `EXPLAIN ANALYZE` before/after → `docs/performance.md`
- [ ] Optimize the slowest query (compare ≥2 SQL versions)
- [ ] Backup files: `pg_dump` + `mongodump` in `db/backup/`

### NoSQL (MongoDB)
- [ ] `activity_logs` collection design (page views, searches, actions)
- [ ] Backend middleware writes logs
- [ ] ≥1 analysis query on the logs

### Backend (FastAPI)
- [ ] Scaffold: `docker-compose.yml`, `.env.example`, `backend/app/` (db pool, config, main)
- [ ] Auth: register, login, change password, JWT, role check (user / operator)
- [ ] Groups: create, join, leave, switch settlement mode
- [ ] Expenses: create / edit (optimistic lock → 409) / soft delete, debt generation
- [ ] Repayments with allocations (original mode); repayments + exchanges (simplified mode)
- [ ] Balances + settlement suggestions (both modes), FX estimate in base currency
- [ ] Cross-group debt transfer
- [ ] My records across groups
- [ ] Operator: currencies, rates, categories, suspend users, reports
- [ ] Write `audit_logs` in the same transaction as each change

### Frontend (React)
- [ ] Login / register
- [ ] Group list + group page (records, balances, suggestions)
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
├── docker-compose.yml          # postgres + mongo
├── .env.example                # DB URLs, JWT secret
├── db/
│   ├── schema.sql              # CREATE TABLE ... (single source of truth)
│   ├── constraints.sql         # triggers / deferred checks for accounting consistency
│   ├── indexes.sql             # CREATE INDEX ... (benchmarked in docs/performance.md)
│   ├── seed/                   # data generation scripts (Faker), real currency/rate data
│   └── backup/                 # pg_dump + mongodump files for submission
├── backend/
│   ├── requirements.txt
│   └── app/
│       ├── main.py             # FastAPI app, CORS, router registration
│       ├── config.py           # env settings
│       ├── db.py               # psycopg connection pool + Mongo client
│       ├── auth.py             # password hashing, JWT, role checks
│       ├── logging_mw.py       # middleware: write behavior logs to Mongo
│       ├── routers/
│       │   ├── auth.py         # register / login / change password
│       │   ├── groups.py       # groups + membership + settlement mode switch
│       │   ├── expenses.py
│       │   ├── repayments.py
│       │   ├── exchanges.py
│       │   ├── transfers.py    # cross-group debt transfer
│       │   ├── balances.py     # balances + settlement suggestions
│       │   └── admin.py        # operator features
│       └── services/
│           ├── settlement.py   # debt matching + net-balance simplification
│           └── fx.py           # exchange-rate lookup
├── frontend/                   # React + Vite
└── docs/
    ├── sql-features.md         # ≥10 features with their SQL/NoSQL (report §4.2.3)
    ├── performance.md          # EXPLAIN ANALYZE before/after indexes
    └── concurrency.md          # where we use transactions/locks and why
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
psql "$DATABASE_URL" -f db/tests/consistency_test.sql   # every line should say PASS
```

Progress is tracked in [TODO](#todo).

### 5.2 NoSQL (MongoDB)

`TODO` Collection `activity_logs`: one document per user action (view group, search, open expense, API call, with timestamp and metadata). It will be used for at least one analysis query (e.g. most-used features, active hours).

## 6. API sketch

All endpoints are under `/api`. Interactive docs are at `http://localhost:8000/docs`.

| Method | Path | Description |
|---|---|---|
| POST | `/auth/register`, `/auth/login` | Account |
| GET/POST | `/groups` | List my groups / create a group |
| POST/DELETE | `/groups/{id}/members/me` | Join / leave |
| PATCH | `/groups/{id}/settlement-mode` | Original → Simplified (one-way) |
| GET/POST | `/groups/{id}/expenses` | List / create expenses |
| PATCH/DELETE | `/expenses/{id}` | Edit / soft delete |
| GET/POST | `/groups/{id}/repayments` | List / create repayments |
| GET/POST | `/groups/{id}/exchanges` | Simplified mode only |
| POST | `/transfers` | Move a debt from group A to group B |
| GET | `/groups/{id}/balances` | Balances per member per currency + suggestions |
| GET | `/me/records` | My records across groups |
| `*` | `/admin/...` | `TODO` Operator features |

## 7. Getting started

> `TODO` These steps will work once the scaffolding is in place.

```bash
# 1. Start databases
cp .env.example .env
docker compose up -d

# 2. Create schema and load data
psql "$DATABASE_URL" -f db/schema.sql -f db/constraints.sql -f db/indexes.sql
python db/seed/generate.py

# 3. Backend
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload        # http://localhost:8000/docs

# 4. Frontend (new terminal)
cd frontend
npm install
npm run dev                          # http://localhost:5173
```

### Restoring from backup

```bash
pg_restore -d "$DATABASE_URL" db/backup/splitmate.dump
mongorestore --uri "$MONGO_URL" db/backup/mongo/
```

## 8. Demo walkthrough

`TODO` Log in as two users in two browser windows, both add expenses to the same group, and show that balances stay consistent.
