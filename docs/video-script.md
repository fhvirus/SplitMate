# Video script (§4.3)

Follows the course spec `DB115-1_requirement.pdf`:

- **Video (§4.3, p.7), due 12/14 23:59:**
  - 10–15 minutes (a little over is fine).
  - In this order: what / why / for whom / features → run the system, with **at least 2 frontends** → system design
    (DB design, normalization) → data collection, performance tuning, transactions and concurrency → reflections and
    future work.
  - **Real voices**: narration that sounds like AI scores low.
  - Upload to YouTube (unlisted is OK) and put the link on page 1 of the report.
  - Also hand in: a summary of at most 100 characters, 1 screenshot, the slides as PDF.

The live demo with the TAs on 12/16 is a separate thing: [live-demo.md](live-demo.md).

The talking points below are **notes, not lines to read**. Say them in your own words; reading a written script is
exactly what sounds like AI. Speakers are assigned by package; fill in who speaks.

**No new slides needed for parts 3–6:** show the figures and tables that are already in the report (ERD, normalization
examples, row counts, benchmark tables, the lock timeline). Either scroll through the report PDF while talking, or
screenshot those figures into a few slides. Part 1 needs one or two simple slides (problem, users, features).

**Reuse the walkthrough already recorded (8:19):** it covers most of part 2. Trim it to about 4 minutes and add a
short clip with two windows side by side (steps d and f below), which the old footage doesn't have.

## Before recording

1. `docker compose down -v && docker compose up -d` (clean data; the demo accounts come back).
2. Log in as the operator `olivia@splitmate.test` and add a rate on the Operator page, e.g. USD → TWD, today, 32.5,
   so the balances show a Net in TWD instead of "No exchange rate". (Or load the ECB rates, `docs/data-generation.md`.)
3. Open **two browser windows side by side**: a normal one and a private one, so each has its own login. This is the
   "at least 2 frontends" the spec asks for.
4. Run [demo-checklist.md](demo-checklist.md) once without recording, to check every step works.
5. Have open: the part-1 slides, `http://localhost:5173`, `http://localhost:5173/docs`, the report PDF (for the ERD and tables).

## Video script (~13½ min)

| # | Time | Part (spec order) | Speaker | On screen |
|---|---|---|---|---|
| 1 | 0:00–1:30 | What, why, for whom, features | D | Slides |
| 2 | 1:30–5:30 | Run the system with 2 frontends | D | Existing walkthrough (trimmed) + a new two-window clip |
| 3 | 5:30–8:30 | System design: DB design, normalization, NoSQL | C | Report 2.1–2.4, 2.7: ERD, data dictionary, normalization |
| 4 | 8:30–10:30 | Data collection, analyses, performance tuning | A | Report 3.1, 3.3, 3.4: row counts, A1–A5 SQL, benchmark tables |
| 5 | 10:30–12:30 | Transactions and concurrency | B or C | Report 3.5–3.6: the lock timeline table |
| 6 | 12:30–13:30 | Reflections and future work | everyone | Report 5 (心得), or the speakers on camera |

### 1. What, why, for whom, features (1:30)

- **Problem:** after a trip or a shared flat, the hard part isn't paying, it's working out who owes whom, especially
  when several people paid and in different currencies.
- **What SplitMate is:** a multi-currency group expense splitter. Groups record expenses, repayments and exchanges,
  and see who owes whom.
- **For whom:** group members (friends, flatmates, travel groups) and **operators** (SplitMate staff who maintain
  currencies, rates and categories, and manage accounts).
- **Features in one slide:** groups (join by ID, leave only when settled); expenses split equally, by ratio or by exact
  amounts, with several payers; repayments that settle specific debts; two settlement modes (original debts or
  simplified net balances, one-way switch); cross-group debt transfer; change history; operator tools.

### 2. Run the system, 2 frontends (4:00)

Follow [demo-checklist.md](demo-checklist.md); this is the order that tells a story. Say what you click and what to
look at.

| Step | Window A | Window B | Point out |
|---|---|---|---|
| a | alice: **Add group** "Trip" (TWD, original debts) | | The group ID to share |
| b | | bob: paste the ID → **Join** (carol joins too) | Joining needs no approval |
| c | Add debt record "Dinner" 300 TWD, split equally | | Balances: alice +200, bob −100, carol −100; History line |
| d | | bob: reload → the record and balances are there | **Data sync between the two frontends** |
| e | | bob: **Fill payoff** → **Save payoff** | The debt and the suggestion disappear |
| f | **Concurrency:** both windows as bob in a group where bob owes; **Fill payoff** in both, **Save** in both at once | | One saves, the other shows "already settled…": no over-payment |
| g | | carol: **Leave** while she owes | Refused: "unsettled balance" |
| h | **Switch to simplified** → confirm | | One way; history records it |
| i | Log in as **olivia** → Operator page | | Overview, users, currencies, rates, categories |
| j | Suspend carol | carol's window: reload → logged out | Takes effect on the next request |
| k | `/docs`: two `PUT /api/expenses/{id}` with the same `version` | | First 200, second **409** "Someone else changed this expense" (edit form is API-only for now) |

Optional if there is time: an exchange and a cross-group transfer in `/docs`.

### 3. System design (3:00)

- **ERD** (3 diagrams: core, currency and rates, transfer and audit log). 15 tables after revising the proposal for the
  TA feedback (was 9).
- **Normalization**, one example per form:
  - 1NF/4NF: payers and splits are two separate tables (two independent multi-valued facts).
  - 2NF: `split_method` moved from `expense_splits` to `expenses` (it depends on the expense only).
  - 3NF: repayments point at debts through `repayment_allocations`, not a stored `group_id`.
  - BCNF: exchange and allocation rates aren't stored; they're computed from the two amounts.
- **Deliberate redundancy:** `expenses.amount` is kept for fast lists, and rule R1 guarantees it equals the sum of
  payers and of splits. **Derived data is not stored:** debt status and balances are views.
- **Consistency in the database:** rules R1–R11 are triggers, e.g. totals add up (R1), no over-payment (R6), leave only
  when settled (R11). The backend checks first for clear messages; the database is the safety net.
- **NoSQL:** MongoDB `activity_logs`, one document per API request (who, which feature, status, time taken, when).
  Why MongoDB: many writes, never updated, fields can grow.

### 4. Data, analyses, performance tuning (2:00)

- **Data:** real ECB exchange rates (68,332 rows); generated: 10,000 users, 20,000 groups, **1,000,000 expenses**,
  11.9 million rows in all; 100,000 MongoDB logs. The generator reuses the backend's splitting code, so the data passes
  every rule (checked).
- **Analyses A1–A5** (one sentence each): top categories per currency, groups with long-unpaid debts, repayment time per
  currency, cross-currency use per month, and **A5 on MongoDB**: busiest and slowest features and busy hours.
- **Tuning A2** (the slowest): EXPLAIN ANALYZE showed a per-debt subquery run 1.8 million times. Index alone −23%,
  rewrite with GROUP BY −42%, both **−45%**. But for one group (what users actually open), the original LATERAL form
  with the index is **3.7 ms vs 2,470 ms**: choose the query shape per use case.

### 5. Transactions and concurrency (2:00)

- **One request = one transaction:** commit at the end, roll back on any error. Multi-row rules are deferred triggers
  checked at commit, so an expense and its rows are saved together or not at all.
- **Lock, then check, then write.** Show the timeline from the report (3.6): two people paying the same debt; the second
  waits on `SELECT … FOR UPDATE` and is then refused.
- **Optimistic locking for edits:** a `version` column; a stale save gets 409 instead of overwriting.
- `FOR SHARE` on the membership and group rows covers "leave while being added" and "switch mode while saving".
- Every case has a test with two real database connections (`backend/tests/test_concurrency.py`).

### 6. Reflections and future work (1:00)

- Each member: **one or two sentences, in their own words** (what they did, what they learned). Use your report 心得.
- Future work: edit, exchange and transfer forms in the web app; settlement suggestions in the base currency; richer
  MongoDB events (searches, pages opened).

## Hand-in checklist (§4.3)

- [ ] Video on YouTube (unlisted is fine), 10–15 min; link on report page 1
- [ ] Summary, at most 100 characters. Draft (99 characters, spaces included):
      「SplitMate 是多幣別群組拆帳系統：成員記錄支出、還款與匯兌，以原始債權或簡化淨額計算誰欠誰；業務經營者維護幣別與匯率。PostgreSQL 觸發器確保帳務一致，MongoDB 記錄操作行為。」
- [ ] 1 screenshot: the group page with records, balances and history (two windows side by side also works)
- [ ] Slides as PDF: the part-1 slides plus the report screenshots used in parts 3–6 (or the report PDF itself; check
      with the TA that it counts)
