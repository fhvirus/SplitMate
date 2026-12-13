# Design decisions

Decisions the team settled after the revised proposal (2026-12-06), with the reason for each.
Open questions stay in the README under **TODO → Decisions (team)**.

## D1. Editing an expense that already has repayments

**Decision:** only the non-money fields can change: `title`, `expense_date`, `category_id`, `notes`.
Changing `amount`, `currency`, `split_method`, payers or splits is rejected with **HTTP 409**.

- "Has repayments" means the same thing as in rule R8: some non-deleted repayment is allocated to
  one of the expense's debts. To change the money fields, delete those repayments first.
- An expense with no repayments can be edited fully (payers, splits and debts are replaced).
- **Why:** changing the money fields means replacing the expense's debts, but a debt that has been
  paid can't be removed (`repayment_allocations.debt_id` is `ON DELETE RESTRICT`). Rejecting the
  edit up front gives the user a clear message instead of a foreign-key error.
- Where: backend check in `routers/expenses.py`; the FK stays as the safety net in the DB.

Details settled while building it (2026-12-08):
- The same non-money-only rule applies to an expense from before a switch to simplified mode (its debts can't be regenerated) and to the target expense of a transfer.
- A money edit replaces the old debts. Allocations from **deleted** repayments that still point at them are removed with them; restoring such a repayment later fails (rule R7: it no longer covers any debt).

## D2. Where balances come from

**Decision:** balances are computed from **unpaid debts** for anything recorded in original mode,
and from the **raw records** for anything recorded in simplified mode.

| Group mode | Balance of a member, per currency |
|---|---|
| Original | Σ remaining of debts owed **to** them − Σ remaining of debts they **owe** (`v_debt_status.remaining`, in the debt's currency) |
| Simplified | Remaining of the debts from **before** the switch (as above) + raw amounts of records made **after** the switch (expenses, repayments, exchanges, as in `v_member_balances`) |

**Why:** a repayment can be made in another currency than the debt (e.g. 3 USD clears a 100 TWD
debt). Summing raw records would show that debtor as −100 TWD / +3 USD while the debt list says
"settled", so the two pages would disagree. Using the debts keeps balances, the debt list and
suggestions consistent. For simplified mode this follows the proposal: "在簡化淨額模式切換時，系統會動態依既有未清償債權計算各成員淨額".

How a record is classified:
- Before the switch: expenses that have `debt_items`, and repayments that have `repayment_allocations`.
  In an original-mode group every repayment must have allocations (R7), and only those expenses create debts (R5).
- After the switch: expenses with no debts, repayments with no allocations, and all exchanges.
- Expenses where the only payer is also the only splitter have no debts, but their net is 0 either way.

Consequences:
- `v_member_balances` implements the table above (`db/constraints.sql`).
- Once a group is in simplified mode, its old original-mode expenses can only get **non-money**
  edits (as in D1). Their debts can't be regenerated, because R5 blocks new `debt_items` in a
  simplified group.

## D3. Settlement suggestions are per currency

**Decision:** for now, suggestions are computed **separately for each currency**. There is no
conversion between currencies.

- Original mode: the remaining amount for each (debtor → creditor, currency), with the debt ids,
  so the client can pre-fill a repayment with its allocations.
- Simplified mode: within each currency, match the largest debtor with the largest creditor
  until everyone is at zero. This keeps the number of payments small.
- **Later:** suggestions and visualizations in the group's base currency (see README TODO).

## D4. Scope of the current backend round

**In this round:** expenses, repayments, balances (per currency, plus a total per member in the base
currency from the latest stored rate, proposal 1.2.3), debt list, and suggestions (per currency).

**Planned but not in this round:**
- exchange endpoints (`routers/exchanges.py`)
- ~~FX cross rates via EUR~~ done 2026-12-13: `services/fx.latest_rate` uses the newer of the direct
  (or inverse) pair and the cross rate via EUR; on the same day the direct pair wins (an operator's
  correction). A total is null only when neither exists. Past records are never re-priced: rates only
  feed the estimated total.

## D5. Rules kept as implemented (were 待討論 in the proposal)

- **Members who have left can't be added to new records** (rule R3). Their old records stay.
  This also means that changing the payers or splits of an expense that includes someone who has left fails,
  because the payers and splits are inserted again and R3 checks every insert.
  For a repayment or exchange, only the date and notes can still be edited after one of its people has left.
  Changing its amounts or people, or deleting it, is rejected (2026-12-10 audit), and so is deleting an expense
  where someone who left paid more or less than their share: it would give them a balance they can no longer
  settle (see D6). Someone who paid exactly their share doesn't block it.
- **An expense with repayments can't be deleted** (rule R8). Delete the repayments first.
- **`expenses.amount` stays** as controlled redundancy. It always equals the sum of the payers and
  the sum of the splits (rule R1, checked at commit). Keeping it makes lists and totals a single-table read.
- **An exchange is always between exactly 2 members**: `user_a` gives `from_amount` to `user_b`,
  `user_b` gives `to_amount` back. The table has one column per side and `CHECK (user_a_id <> user_b_id)`.
  The rate is not stored; it is `to_amount / from_amount`.

## D6. Leaving needs a zero balance (2026-12-08)

**Decision:** a member can leave a group only when their balance (D2, `v_member_balances`) is 0 in
every currency: they owe nothing and are owed nothing. Rule R11, DB trigger `leave_needs_zero_balance`.
In original mode, every debt owed by or to them must also be paid: a net 0 can hide a debt
owed to them (2026-12-09 audit).

**Why:** R3 stops a member who left from being on new records, including repayments. Someone who
left with a debt could never repay it (and nobody could repay one owed to them) without re-joining.
This narrows the proposal's 「退出群組不會刪除既有紀錄或未結清餘額」: records still stay, but
unsettled balances must be settled first.
