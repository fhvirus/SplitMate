# Mismatches between the revised proposal and the repo

The revised proposal (2026-12-06) is **left as submitted**. This file lists where the repo differs
from it, so the final report can describe the system as built. Decisions are in
[`decisions.md`](decisions.md). Checked against the `skeleton` branch on 2026-12-08.

## 1. Behaviour

| # | Proposal says | Repo does | Status |
|---|---|---|---|
| M1 | A cross-currency repayment clears the debt (1.2.2), and balances are shown per currency (1.2.3) | `v_member_balances` sums raw records, so after 3 USD clears a 100 TWD debt the debtor shows −100 TWD / +3 USD while `v_debt_status` says "settled" | Fixed: `v_member_balances` follows D2 (balances from unpaid debts) |
| M2 | Switching to simplified mode computes net balances from unpaid debts (2.2) | `v_member_balances` uses raw records, not unpaid debts | Fixed: `v_member_balances` follows D2 |
| M8 | Leaving keeps unsettled balances (1.2.1) | A member can leave only with a zero balance (R11), because R3 would stop them from ever settling | Decided: D6 |
| M3 | Only **deleting** an expense with repayments is blocked (1.2.4) | Editing its amounts is also impossible: `repayment_allocations.debt_id` is `ON DELETE RESTRICT`, so its debts can't be replaced | Decided: D1 (only non-money fields editable) |
| M4 | Members who leave keep their old records (1.2.1, 待討論) | R3 runs on every insert, so changing the payers/splits of an expense that includes a former member fails | Decided: D5 (kept, documented) |
| M5 | Original-mode expenses keep their debts after the switch (1.2.1) | R5 blocks new `debt_items` in simplified groups, so pre-switch expenses can only get non-money edits after the switch | Follows from D1/D2 |
| M6 | Rate = paid amount / applied amount (1.2.2) | Nothing checked that paid = applied when the repayment and the debt are in the same currency | Fixed: backend check in `routers/repayments.py` (422) |
| M7 | Balances are estimated in the base currency with the rate's date (1.2.3) | No rates are loaded, and `services/fx.py` can't compute cross rates via EUR (ECB only publishes EUR-based rates) | Planned, not this round (D4) |

## 2. Data dictionary vs `db/schema.sql`

| Item | Proposal | Schema |
|---|---|---|
| Group / transfer ids | `char(36)` | `UUID` |
| Currency columns | `varchar(3)` | `CHAR(3)` |
| `GROUP.Created_at`, `GROUP_MEMBER.Joined_at` / `Left_at` | `datetime` | `TIMESTAMPTZ` |
| Enum values | Capitalised (`Original`, `Equal`, `User`, `Market`, …) | Lowercase (`original`, `equal`, `user`, `market`, …) |
| `EXPENSE_SPLITTER.Weight` | "only used by Ratio" | Not enforced: there is no CHECK linking `weight` to `split_method` |
| `AUDIT_LOG.Action` | {Create, Update, Delete, …} | Also `restore`, `join`, `leave` and `switch` |
| `CURRENCY.Minor_unit` | 0–4 | CHECK allows 0–4, but every amount column is `NUMERIC(14,2)`, so a currency with 3 or 4 decimals (e.g. KWD) can't be stored exactly. All seeded currencies use 0 or 2. Operators should not add 3- or 4-decimal currencies unless the money columns are widened |
| Table names | `USER`, `GROUP`, `EXPENSE_SPLITTER`, … | `users`, `groups`, `expense_splits`, … (the reserved-word reason is given in the proposal) |

## 3. Code issues found during the check (not proposal mismatches)

- ~~`services/settlement.compute_splits`: an `exact` split with no `owed_amount` raises `TypeError` → HTTP 500.~~ Fixed: it now raises `SplitError` → 422 with a message.
- ~~Splits were always rounded to cents, even for currencies without decimals (1000 JPY / 3 → 333.34).~~ Fixed: rounding follows `currencies.minor_unit`.
- A `ForeignKeyViolation` always returns "Referenced row not found", even when the cause is a RESTRICT
  (e.g. trying to remove a paid debt). That message is misleading.
- ~~The 16 consistency tests were not re-run during this check.~~ Now run by `pytest` on a fresh database, all passing (see [`rules.md`](rules.md)).
