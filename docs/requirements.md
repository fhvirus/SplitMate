# Course requirements tracker

Every requirement of the final project, from the course spec **`DB115-1_project.pdf`**
(資料庫管理 115-1 期末專案, on NTU COOL). **Ref** = section and page in that PDF.
Quotes are short excerpts; when in doubt, the PDF wins.

Status: ✅ done · 🟡 partly / material exists but not final · ❌ not started.
Put your name in **Who** when you take an item.

**"Proposal" below** means the revised proposal (`proposal_revised.tex`, ERD sources `erd_*.tex`, PDF). It is **not in this
repo** during development; ask the team for the folder. Copy what the report needs into the repo before submitting.

## Deadlines (§1, p.1, 表 1)

| Item | Deadline | Ref |
|---|---|---|
| Report PDF + system (GitHub) + video | **12/14 (Mon) 23:59:59** (C1) | §1 p.1 |
| Live demo with the TAs | **12/16 (Wed)** 9:10–12:10 or 18:25–21:05 (C2) | §1 p.1, §6 p.8 |
| Video viewing + peer feedback | **12/30 (Wed) 08:00** (C3) | §1 p.1, §7 p.8 |
| Late penalty | < 6 h: ×0.9 · 6–24 h: ×0.5 · > 24 h: 0 | §8 p.9 |

## 1. The system

| # | Requirement | Ref | Status | Where / notes | Who |
|---|---|---|---|---|---|
| S1 | Covers **general users** (一般使用者) and **operators** (業務經營者). Analysts and sysadmins do **not** use the system: no features for them | §3.1 p.2–3 | ✅ | Users ✅. Operators ✅: API (`routers/admin.py`) and page (`pages/Admin.jsx`), demo login `olivia@splitmate.test` | |
| S2 | Operators maintain the data users access (「維護…供一般使用者存取的資料」) | §3.1 p.2 | ✅ | Currencies, categories, rates, suspend users: `routers/admin.py`, `pages/Admin.jsx` | |
| S3 | Frontend–backend separation through an API | §3.2 p.3 | ✅ | REST API (`/api`), React via Vite proxy | |
| S4 | One frontend for all roles; what you can do depends on the role after login | §4.2.2 p.6 | ✅ | `App.jsx` shows the Operator link by role; `/admin` page for operators only | |
| S5 | GUI with complete, correct functions and some aesthetics (UI/UX not graded much) | §3.2 p.3 | 🟡 | Login, register, friends/groups, group page (debt and payoff records, balances, suggestions, history, switch, leave), operator page. Not yet: edit forms, exchange and transfer forms, a "my records" page (API only) | |
| S6 | Client–server: backend + DB on the server, frontend may run elsewhere | §3.2 p.3 | ✅ | Docker Compose; see README "Architecture" | |
| S7 | Demo **≥2 frontends on one backend**, showing correct **data sync and concurrency control** | §3.2 p.3, §4.3 p.7 | 🟡 | Two windows paying the same debt at once: works in the web app, checked 2026-12-13 ([concurrency.md](concurrency.md) "Demo script", [demo-checklist.md](demo-checklist.md)). The stale-edit 409 needs an edit form; show it in `/docs` until then | |
| S8 | At least **two databases**: relational for transactions, NoSQL for behaviour data | §3.2 p.3 | ✅ | PostgreSQL + MongoDB `activity_logs` | |

## 2. Relational database

| # | Requirement | Ref | Status | Where / notes | Who |
|---|---|---|---|---|---|
| R1 | **≥10 tables** | §3.2.1 p.4 | ✅ | 15 tables, `db/schema.sql`, [schema-diagram.md](schema-diagram.md) | |
| R2 | **≥1 table with ≥10,000 rows**; 1–2 tables naturally large, used by features and multi-table joins | §3.2.1 p.4 | ✅ | 1,000,000 expenses; 11,926,829 total PostgreSQL rows | |
| R3 | Real data where possible; otherwise generated, as realistic as possible | §3.2.1 p.3–4, §8 2(a) p.9 | ✅ | 68,332 real ECB rates and synthetic transaction data; docs/data-generation.md | |
| R4 | Good schema design; normalization considered, trade-offs explained | §3.2.1 p.4 | ✅ | Proposal §2.4, [schema-changes.md](schema-changes.md) (incl. kept redundancy `expenses.amount`) | |
| R5 | Indexes | §3.2.1 p.4 | ✅ | Baseline and two additional indexes; docs/performance.md | |
| R6 | Transaction management and concurrency control | §3.2.1 p.4 | ✅ | One transaction per request, triggers R1–R11, locks, optimistic locking: [concurrency.md](concurrency.md), [rules.md](rules.md) | |
| R7 | Avoid destroying data by mistake: think about a status / "deleted" flag instead of `DELETE`, and about `ON DELETE CASCADE` | §3.2.1 p.4 (footnote 1) | ✅ | Soft delete (`is_deleted`), users have `status`, leaving keeps the row; `ON DELETE CASCADE` only from an expense to its own payers/splits/debts and from a repayment to its own allocations; both parents are only soft-deleted | |
| R8 | **Database backup** files in the GitHub repo | §4.1 p.5 | 🟡 | Backups made and restore-tested; committed once at final submission to keep git history small: [db/backup/README.md](../db/backup/README.md) | |

## 3. NoSQL database

| # | Requirement | Ref | Status | Where / notes | Who |
|---|---|---|---|---|---|
| N1 | A scenario that really suits NoSQL; that data stored in NoSQL | §3.2.2 p.4 | ✅ | One document per API request, `backend/app/logging_mw.py` | |
| N2 | At least one collection, used by **≥1 analysis** | §3.2.2 p.4 | ✅ | A5: `db/analysis/a5.js` (aggregation pipeline: busiest and slowest features, error rate, busy hours), [sql-features.md](sql-features.md) | |

## 4. GitHub repo and README (§4.1, p.5)

| # | Requirement | Ref | Status | Where / notes | Who |
|---|---|---|---|---|---|
| G1 | All code on GitHub | §4.1 p.5 | ✅ | Everything is merged into `main` (what the TAs clone). Keep merging work into `main` before 12/14 23:59 | |
| G2 | `README.md` with intro, **install steps**, and a short example or tutorial | §4.1 p.5 | ✅ | README Quick Start, [user-guide.md](user-guide.md) | |
| G3 | TAs follow the README: install problems cost **up to 10 points** → test on a clean machine | §4.1 p.5 | 🟡 | A fresh clone of `main` installed with the Quick Start alone and passed all tests (2026-12-13, same laptop, separate Docker project). Still worth one run on another laptop | |

## 5. Written report (≤20 A4 pages, PDF on NTU COOL; §4.2, p.5–7)

| # | Requirement | Ref | Status | Where / notes | Who |
|---|---|---|---|---|---|
| P1 | Page 1: student IDs, names, group number, GitHub link, YouTube link | §4.2 p.5 | ❌ | | |
| P2 | **System analysis**: users, their roles, what they can do. Text is enough; standard features (account, login, password) only briefly; focus on what readers wouldn't guess | §4.2.1 p.5 | 🟡 | Proposal §1 (revised) | |
| P3 | **ER diagram** + text | §4.2.2 p.5 | 🟡 | Proposal ERD (`proposal_revised/erd_*.tex`) | |
| P4 | **Relational schema diagram** + text | §4.2.2 p.5 | 🟡 | Proposal §2.2; [schema-diagram.md](schema-diagram.md) | |
| P5 | **Data dictionary** | §4.2.2 p.5 | 🟡 | Proposal §2.3; differences in [proposal-mismatches.md](proposal-mismatches.md) §2 | |
| P6 | **Normalization**: how far and why; which normal form | §4.2.2 p.5–6 | 🟡 | Proposal §2.4, [schema-changes.md](schema-changes.md) §1 | |
| P7 | **Frontend**: functions per role and the steps to use them (text is OK) | §4.2.2 p.6 | 🟡 | [user-guide.md](user-guide.md) describes every page and its steps, including the operator page; report text TODO | |
| P8 | **Client–server**: what runs on the server, what on the client, how they communicate | §4.2.2 p.6 | 🟡 | README "Architecture" | |
| P9 | **NoSQL**: short text, any form | §4.2.2 p.6 | 🟡 | README §5.2; why MongoDB and the A5 analysis: [sql-features.md](sql-features.md) A5. Report text TODO | |
| P10 | **Data creation**: where the data comes from / how it was generated, **row count per table** | §4.2.3 p.6 | 🟡 | Data sources and all 15 table counts documented in docs/data-generation.md; report integration pending | |
| P11 | **≥10 features with their SQL/NoSQL** and what happens after they run: **≥5 user/operator** (the most used ones), **≥5 analysis** (complex, decision value, **≥1 NoSQL**). Write SQL even if an ORM is used | §4.2.3 p.6 | 🟡 | Material complete: 7 user features and 5 analysis queries (A1–A4 PostgreSQL, A5 MongoDB) in [sql-features.md](sql-features.md); report text TODO | |
| P12 | **Optimization** of the most complex / slowest of those queries: what was analysed (e.g. comparing SQL versions), which **indexes** (with syntax), how much faster. Needs a lot of data (「幾百萬筆」) | §4.2.3 p.6–7 | 🟡 | A2 benchmark completed; 45.14% median execution time reduction; report integration pending | |
| P13 | **Transactions and concurrency**: where needed and how handled | §4.2.3 p.7 | 🟡 | [concurrency.md](concurrency.md), [rules.md](rules.md): material ready, report text TODO | |
| P14 | **Division of work**, and **one reflection paragraph per member** | §4.2.4 p.7 | ❌ | | |

## 6. Video (§4.3, p.7)

| # | Requirement | Ref | Status | Where / notes | Who |
|---|---|---|---|---|---|
| V1 | 10–15 min (a bit over is OK), on YouTube (unlisted OK), link on report page 1 | §4.3 p.7 | ❌ | | |
| V2 | ≤100-word summary, 1 screenshot, the slides as PDF | §4.3 p.7 | ❌ | | |
| V3 | Order: what / why / for whom / features → run the system (**≥2 frontends**) → system design (DB design, normalization) → data collection, performance tuning, transactions + concurrency → reflections + future work | §4.3 p.7 | ❌ | | |
| V4 | Real voices: **AI-sounding narration scores low** | §4.3 p.7 | ❌ | | |

## 7. Live demo (§6, p.8)

| # | Requirement | Ref | Status | Where / notes | Who |
|---|---|---|---|---|---|
| D1 | Bring a laptop that runs the system | §6 p.8 | ❌ | Fix the README Security TODOs first (ports, `JWT_SECRET`) | |
| D2 | Mostly Q&A: why this design, how to extend it; may be challenged on **normalization vs performance, concurrency, indexes** | §6 p.8 | ❌ | Rehearse with [schema-changes.md](schema-changes.md), [concurrency.md](concurrency.md), [performance.md](performance.md) | |

## 8. Feedback (§7, p.8; graded in §8.3, p.9)

| # | Requirement | Ref | Status | Who |
|---|---|---|---|---|
| F1 | Each student: watch **≥10 other groups**, score + **≥50 characters** each (+0.3 per extra group) | §7 p.8, §8 3(a) p.9 | ❌ | everyone |
| F2 | Each student: score + **≥20 characters** for every teammate | §7 p.8, §8 3(b) p.9 | ❌ | everyone |

## Grading (§8, p.8–9), for prioritising

| Part | Points | What counts |
|---|---|---|
| Proposal | 20 | done |
| (a) Topic, scope, data complexity, completeness, **data volume and realism** | 15 | R2, R3, S1–S2 |
| (b) Database design (relational + NoSQL fit) | 15 | R1, R4, R7, N1–N2 |
| (c) **Indexes, query optimization, transactions + concurrency** | 15 | R5, R6, P12, P13 |
| (d) UI and front/back-end architecture | 10 | S3–S7 |
| (e) Video delivery + live demo answers (also colours a–d) | 5 | V1–V4, D1–D2 |
| Peer + team feedback | 20 | F1, F2 |
