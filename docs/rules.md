# Business rules: where each is enforced and how it is tested

Every rule from the revised proposal, plus the team decisions in [`decisions.md`](decisions.md),
with **where it is enforced** and **which test checks it**.

Run all tests (needs the Docker stack running):

```bash
docker compose exec backend pytest            # everything
docker compose exec backend pytest -k R6      # only cases whose name contains "R6"
```

Tests run against a **fresh database `splitmate_test`** built from `db/*.sql` on every run, so your dev data is never touched.

| Test file | What it checks |
|---|---|
| `db/tests/consistency_test.sql` | Database rules (triggers, CHECKs, FKs, views) in plain SQL. Each `expect_ok` / `expect_fail` case runs as one pytest test via `backend/tests/test_db_rules.py`; pytest reports it under the case's name. |
| `backend/tests/test_auth.py` | Accounts, login, roles |
| `backend/tests/test_groups.py` | Groups, membership, change history |
| `backend/tests/test_seed.py` | Demo data |
| `backend/tests/test_expenses.py`, `test_repayments.py` | Expense and repayment endpoints |
| `backend/tests/test_settlement.py` | Split and debt calculation (pure functions + 500 random cases + DB R1/R2 check) |
| `backend/tests/test_concurrency.py` | Races between two real DB connections (delete vs. repay, two repayments of one debt) |

**Status** column: ✅ enforced and tested · 🟡 enforced and documented, but no test yet · ⏳ planned (endpoint not built yet).
"DB" means PostgreSQL itself refuses the bad write, whatever the backend does. The rule numbers R1–R10 match the proposal's table 帳務一致性規則.

## 1. Accounts and roles (proposal 1.1, 1.2.5)

| Rule | Enforced by | Verified by | Status |
|---|---|---|---|
| Email is unique, case-insensitive | DB `UNIQUE(email)` + backend lower-cases it; returns 409 | `test_register_duplicate_email_any_case` | ✅ |
| Valid email, name 1–30 chars, password ≥ 8 chars | Backend `schemas.RegisterIn` (422) | `test_register_rejects_bad_input` | ✅ |
| Password ≤ 72 **bytes** (bcrypt ignores the rest; 24 Chinese characters = 72 bytes), on register, password change and the demo seed | Backend `schemas.password_problem` (422; the seed logs a warning and creates nothing) | `test_password_limit_is_bytes_not_characters`, `test_change_password`, `test_seed_refuses_a_password_register_would_refuse` | ✅ |
| Wrong email and wrong password get the same message (no account probing) | Backend `routers/auth.login` | `test_login` | ✅ |
| Every endpoint except register/login/health/reference data needs a valid token | Backend `auth.get_current_user` | `test_requests_need_a_valid_token` | ✅ |
| A suspended account can't log in, and its existing tokens stop working | Backend `routers/auth.login` (403), `get_current_user` (401) | `test_suspended_user_is_locked_out` | ✅ |
| Changing the password needs the old one | Backend `routers/auth.change_password` | `test_change_password` | ✅ |
| Operator (業務經營者) routes need `role = operator`, checked on every request | Backend `auth.require_operator` (403) | `test_operator_routes_need_operator_role` | ✅ |
| Operator features: currencies, rates, categories, suspending users, reports | Backend `routers/admin.py` | — | ⏳ |

## 2. Groups and membership (proposal 1.2.1)

| Rule | Enforced by | Verified by | Status |
|---|---|---|---|
| Creating a group makes the creator its first member | Backend `routers/groups.create_group` (same transaction) | `test_create_group_makes_creator_a_member_and_logs_it` | ✅ |
| Base currency must be a known currency | DB FK `groups.base_currency → currencies` (422) | `test_create_group_unknown_currency` | ✅ |
| Only current members can see a group; others get 404, which doesn't reveal that the group exists | Backend `deps.require_member` | `test_non_member_cannot_see_group`, `test_leave_keeps_membership_row_and_history` | ✅ |
| Anyone can join any group by its id, with no invitation or approval | Backend `routers/groups.join_group` | `test_join_by_id_without_approval`, `test_join_unknown_group` | ✅ |
| Joining twice changes nothing (no second history entry) | Backend `join_group` (`ON CONFLICT … WHERE left_at IS NOT NULL`) | `test_join_twice_changes_nothing` | ✅ |
| Leaving keeps the member's records. The membership row stays, with `left_at` set | Backend `routers/groups.leave_group` (no delete) | `test_leave_keeps_membership_row_and_history` | ✅ |
| **R11** A member can leave only when their balance is 0 in every currency (D6), owed or owing; in original mode also with no unpaid debt owed by or to them (a net 0 isn't enough: the other side could never repay them). Otherwise 422 | DB trigger `leave_needs_zero_balance` (reads `v_member_balances`, `v_debt_status`) | `test_leave_needs_a_zero_balance_original_mode` (incl. a cross-currency repayment), `test_leave_needs_no_open_debts_in_original_mode`, `…_simplified_mode`, race `test_add_first_then_leave_is_rejected` | ✅ |
| Re-joining reopens the membership: `left_at` is cleared and `joined_at` restarts; the earlier period stays in the history | Backend `join_group` | `test_rejoin_after_leaving` | ✅ |
| `left_at ≥ joined_at` | DB CHECK | SQL `CHECK left_at before joined_at` | ✅ |
| All members have the same permissions (no admin role inside a group) | By design: endpoints only check membership (`require_member`) | — (no role column exists) | 🟡 |
| **R3** Payers, splitters, repayment parties and exchange parties must be **current** members. Members who left can't be added to new records, and records with them can't be deleted or change amounts (D5) | DB triggers `payer_is_member`, `splitter_is_member`, `repayment_parties_are_members`, `exchange_checks`, `expense_delete_guard` | SQL `R3 non-member (dave) as splitter`, `R3 non-member (dave) as payer`, `R3 member who left (carol) as splitter`, `R3 member who left (carol) as repayment payer`, `R3 non-member (carol) in an exchange`, `test_left_member_blocks_*` | ✅ |
| **R4** The mode can only go original → simplified, never back | DB trigger `group_mode_one_way` | SQL `R4 simplified -> original` | ✅ |
| **R4** The switch time is recorded in `mode_switched_at` | DB trigger `group_mode_one_way` | SQL `R4 original -> simplified sets mode_switched_at` | ✅ |
| Switching is done with `PATCH /groups/{id}/settlement-mode` by any member; switching an already simplified group changes nothing and isn't logged again; after the switch, new expenses make no debts and old unpaid debts stay in the balances (D2) | Backend `routers/groups.switch_to_simplified` (`UPDATE … WHERE settlement_mode = 'original'`) | `test_switch_to_simplified_once` | ✅ |
| **R3/R4/R5** hold when two requests run at the same moment: the checks lock what they read (`FOR SHARE` on the membership row and on the group row), so a leave or a mode switch waits for a running save, or the save waits and then sees the change | DB functions `assert_member`, `group_mode` | `test_leave_first_then_add_them_is_rejected`, `test_switch_first_then_add_debt_is_rejected` | ✅ |
| R3 only checks when people, amounts or `is_deleted` change: editing the date or notes of a repayment (or exchange) works after someone in it has left | DB `trg_member_repayment`, `trg_exchange_checks` (return early when the people are unchanged) | `test_notes_edit_after_payer_left` | ✅ |
| Switch-mode endpoint | Backend `PATCH /groups/{id}/settlement-mode` | — | ⏳ |

## 3. Expenses (proposal 1.2.2)

| Rule | Enforced by | Verified by | Status |
|---|---|---|---|
| One split method per expense, one of {equal, ratio, exact} | DB: column `expenses.split_method` + CHECK | SQL `CHECK split_method outside {equal, ratio, exact}` | ✅ |
| Amounts > 0 | DB CHECKs on every amount column | SQL `CHECK expense amount 0` | ✅ |
| Currency must exist | DB FK → `currencies` | SQL `FK expense in a currency that does not exist` | ✅ |
| **R1** Σ paid = Σ owed = expense amount (checked at COMMIT) | DB constraint triggers `expense_*_consistency` | SQL `R1 valid expense …`, `R1 paid 700 for a 1000 expense`, `R1 owed 100+150 = 250 for a 300 expense` | ✅ |
| **R2** Original mode: the expense's debts match each person's paid − owed (at COMMIT) | DB constraint trigger `debt_items_consistency` | SQL `R2 debt amount does not match splits` | ✅ |
| A debt's creditor ≠ debtor | DB CHECK | SQL `CHECK debt creditor = debtor` | ✅ |
| **R5** Debts only exist in original-mode groups | DB trigger `debt_original_only` | SQL `R5 debt item in a simplified-mode group` | ✅ |
| **D1** An expense with repayments only accepts non-money edits (title, date, category, notes); money edits → 409 | Backend `routers/expenses.update_expense` (expense row locked `FOR UPDATE`, so a repayment can't sneak in between check and write); DB FK RESTRICT as safety net | `test_d1_with_repayments_only_non_money_edits`, `test_money_edit_allowed_again_after_repayment_is_deleted` | ✅ |
| Same for an expense from before the switch to simplified mode (M5), and for the target expense of a transfer | Backend `update_expense` (409) | `test_pre_switch_expense_only_non_money_edits`; transfer case: no test until transfers exist | ✅ / ⏳ |
| A non-money edit leaves payers, splits and debts untouched (so it works even if someone in them has left; changing the people re-checks R3) | Backend `update_expense` (money compared first) | `test_edit_non_money_fields_keeps_debts`, `test_edit_keeps_a_member_who_left_unless_people_change` | ✅ |
| Payers: at least one, nobody twice, amounts in the currency's decimals, total = expense amount | Backend `services/settlement.check_payers` (422) | `test_create_rejects_bad_input` | ✅ |
| A currency or category must be active to be newly chosen (an old expense may keep a deactivated one) | Backend `routers/expenses._check_reference` (422) | `test_inactive_currency_can_not_be_chosen`, `test_create_rejects_bad_input` | ✅ |
| Amounts < 10¹², weights < 10⁶, ids in BIGINT range (the column limits) | Backend `schemas.Money`, `Weight`, `Id` (422 instead of a DB error 500) | `test_create_rejects_bad_input[…less than]` | ✅ |
| Only current members can read or change a group's expenses (404 otherwise) | Backend `require_member` / `_load_for_write` | `test_non_member_gets_404` | ✅ |
| **R8** An expense with (non-deleted) repayments can't be deleted; once those repayments are deleted, it can | DB trigger `expense_delete_guard` | SQL `R8 soft-delete an expense that has repayments`, `R8 delete expense after its repayment is soft-deleted` | ✅ |
| **R8 + R6 race** Deleting an expense while someone repays it: whichever locks first wins, the other is rejected | DB: `allocation_checks` reads the expense `FOR SHARE`; the delete's row lock makes the other wait | `test_delete_first_then_repay_is_rejected`, `test_repay_first_then_delete_is_rejected` | ✅ |
| Splits add up exactly to the amount: each part is rounded down to the currency's smallest unit, and leftover units go to the largest remainders | Backend `services/settlement.compute_splits` | `test_equal_split_adds_up_and_gives_leftover_cent_to_first`, `test_ratio_split_rounding_goes_to_largest_remainder`, `test_invariants_on_500_random_expenses` | ✅ |
| Amounts respect the currency's decimals (`currencies.minor_unit`: TWD 2, JPY 0; the DB allows at most 2, the size of the money columns) | Backend `compute_splits` / `check_precision` (422); DB CHECK on `currencies.minor_unit` | `test_equal_split_in_a_currency_without_decimals`, `test_compute_splits_rejects[…decimal places]` | ✅ |
| Split input is complete: exact needs an amount for everyone (and a total equal to the expense), ratio needs a weight > 0, nobody listed twice, nobody's share rounds to 0 | Backend `compute_splits` (`SplitError` → 422, handler in `main.py`) | `test_compute_splits_rejects` (13 cases) | ✅ |
| Debt generation: per person, net (paid − owed) = owed to them − owed by them; at most one debt per pair; at most (people with a nonzero net − 1) debts; no debt for someone who paid exactly their share | Backend `services/settlement.generate_debts` (largest debtor pays largest creditor); DB R2 re-checks it at COMMIT | `test_single_payer_…`, `test_payer_who_does_not_share`, `test_several_payers_…`, `test_paying_exactly_your_share_creates_no_debt`, `test_invariants_on_500_random_expenses`, `test_database_accepts_generated_debts` (40 random expenses accepted by the real R1/R2 triggers) | ✅ |

## 4. Repayments and exchanges (proposal 1.2.2)

| Rule | Enforced by | Verified by | Status |
|---|---|---|---|
| A repayment's payer ≠ payee | DB CHECK | SQL `CHECK repayment payer = payee` | ✅ |
| One repayment can settle several debts, or part of one | DB table `repayment_allocations` | SQL `R6 bob repays 60 of his 100 debt (partial)` | ✅ |
| **R6** Payer = the debt's debtor, payee = its creditor | DB trigger `allocation_checks` | SQL `R6 carol pays toward bob's debt` | ✅ |
| **R6** The repayment and the debt are in the same group | DB trigger `allocation_checks` | SQL `R6 repayment in Club settles a debt from Trip` | ✅ |
| **R6** A debt whose expense is deleted can't be repaid | DB trigger `allocation_checks` | SQL `R6 repay a debt whose expense is deleted` | ✅ |
| **R6** Σ settled ≤ debt amount, safe under concurrent repayments (`SELECT … FOR UPDATE` on the debt) | DB trigger `allocation_checks` | SQL `R6 bob repays 60 more (would total 120 > 100)`; `test_two_repayments_of_the_same_debt_at_once`; API `test_create_rejects[over_pay…]` | ✅ |
| Cross-currency repayment: paid (repayment currency) and applied (debt currency) are stored; rate = applied / paid | DB columns `paid_amount`, `applied_amount` | SQL `R6 cross-currency: carol pays 3 USD for 100 TWD debt` | ✅ |
| Same currency → paid = applied (M6) | Backend `routers/repayments._check` (422) | `test_create_rejects[same_currency_rate…]` | ✅ |
| A repayment's allocations: at least one in original mode, none in simplified mode; each debt once; paid amounts add up to the repayment; amounts in the right currency's decimals; the debt belongs to this group, isn't from a deleted expense, and is owed by payer to payee | Backend `routers/repayments._check` (422, clear messages); DB R5/R6/R7 again | `test_create_rejects` (10 cases), `test_simplified_mode_takes_no_allocations` | ✅ |
| Any member can record a repayment between two other members | By design (`created_by` records who did) | `test_someone_else_can_record_it` | ✅ |
| Editing a repayment: date and notes always; people, amounts and allocations not on one from before the switch to simplified mode or from a transfer (409). Its own earlier payment doesn't count against the new one | Backend `routers/repayments.update_repayment` | `test_edit_notes_keeps_allocations_and_money_edit_reallocates`, `test_pre_switch_repayment_only_date_and_notes` | ✅ |
| Locks are always taken expense first, then debt; if two transactions still deadlock, the client gets 409 "try again" and nothing is saved | DB `allocation_checks` lock order; backend handler for `DeadlockDetected` in `main.py` | Lock order: indirectly by the race tests; deadlock handler: no test (hard to trigger on purpose) | 🟡 |
| **R7** An original-mode repayment is fully allocated to debts (at COMMIT) | DB constraint triggers `repayment_consistency`, `allocation_consistency` | SQL `R7 original-mode repayment with no allocation` | ✅ |
| **R5** Allocations only in original-mode groups | DB trigger `allocation_checks` | SQL `R5 allocation from a simplified-mode repayment` | ✅ |
| Restoring a deleted repayment can't over-pay its debts | DB trigger `repayment_restore` (re-runs R6) | SQL `restore setup …`, `restore a deleted repayment that would over-pay its debt` | ✅ |
| **R5** Exchanges only in simplified-mode groups | DB trigger `exchange_checks` | SQL `R5 exchange in original-mode group`, `R5 exchange in a simplified-mode group is allowed` | ✅ |
| An exchange is between two different members, in two different currencies | DB CHECKs | SQL `CHECK exchange from = to currency`, `CHECK exchange user_a = user_b` | ✅ |
| Exchange endpoints, market or manual rate (D4: not this round) | Backend `routers/exchanges.py` | — | ⏳ |

## 5. Balances and queries (proposal 1.2.3)

| Rule | Enforced by | Verified by | Status |
|---|---|---|---|
| Debt status (unpaid / partial / settled) is computed from repayments, never stored | DB view `v_debt_status` | SQL `view: debt 1 settled …`, `view: 20 of 50 paid -> partial, remaining 30; deleted expense hidden` | ✅ |
| Deleted expenses and deleted repayments don't count | DB views (filter `is_deleted`) | same view tests | ✅ |
| **D2** Balances come from unpaid debts (original mode, and pre-switch records in simplified mode), plus raw amounts of simplified-mode records; a cross-currency repayment counts as the amount it settles (M1) | DB view `v_member_balances`; `GET /groups/{id}/balances` | `test_balances.py`: `test_original_mode`, `test_simplified_mode_per_currency`, `test_after_switch_old_debts_and_new_records_add_up` | ✅ |
| **D3** Suggestions per currency. Original mode: what's unpaid per (debtor → creditor, currency), with the debt ids oldest first. Simplified mode: largest debtor pays largest creditor until everyone is at 0 (at most n−1 payments) | Backend `routers/balances.settlement_suggestions`, `services/settlement.suggest_repayments` | same API tests; `test_suggestions_*` in `test_settlement.py` (incl. 300 random cases) | ✅ |
| Debt list filter: `status` = open / unpaid / partial / settled; anything else is 422 | Backend `routers/balances.group_debts` | `test_original_mode`, `test_settled_group_is_empty_and_bad_status_is_422` | ✅ |
| Only current members see balances, debts and suggestions (404 otherwise) | Backend `require_member` | `test_balances.py::test_non_member_gets_404` | ✅ |

## 6. Change history, concurrency, transfers (proposal 1.2.3, 1.2.4)

| Rule | Enforced by | Verified by | Status |
|---|---|---|---|
| Every change is logged (who, what, when) in the same transaction as the change | Backend `services/audit.write_audit`, called by each write endpoint | `test_create_group_makes_creator_a_member_and_logs_it`, `test_join_by_id_without_approval`, `test_leave_keeps_membership_row_and_history` (group, join, leave); `test_create_original_mode_generates_debts`, `test_edit_*`, `test_soft_delete` (expense); `test_repay_a_whole_debt`, `test_delete_reopens_the_debt_and_unblocks_the_expense` (repayment) | ✅ |
| Group history: every logged change of the group, newest first, with who did it; members only | Backend `routers/groups.group_history` | `test_history_newest_first_with_names` | ✅ |
| My records: expenses, repayments and exchanges I'm part of, only in groups I'm a current member of (optionally one group); `my_net` = how each record moves my balance | Backend `routers/balances.my_records` | `test_my_records_across_groups` | ✅ |
| One request = one transaction: everything is written, or nothing | Backend `db.get_conn` (commit on success, rollback on error) | Indirectly, by every deferred-rule test | 🟡 |
| Delete = soft delete (`is_deleted`), nothing is hard-deleted; deleting twice changes nothing; a deleted expense can't be edited (409) | DB: FKs are RESTRICT; endpoints set `is_deleted` | `test_soft_delete`, `test_delete_blocked_by_repayments` (expenses); `test_delete_reopens_the_debt_and_unblocks_the_expense`, `test_stale_version_and_deleted_are_conflicts` (repayments) | ✅ |
| **R10** Every update bumps `version` and `updated_at` | DB triggers `*_version` | SQL `R10 edit bumps version 1 -> 2` | ✅ |
| Concurrent edits: the second save gets 409 ("edited by someone else") and nothing is overwritten | Backend `update_expense`: row lock + version check + `UPDATE … WHERE version = %s` | `test_stale_version_is_a_conflict` (expenses), `test_stale_version_and_deleted_are_conflicts` (repayments) | ✅ |
| **R9** A cross-group transfer has exactly one repayment in the source group and one expense in the target group, with the right people (at COMMIT) | DB constraint triggers `transfer_*_consistency` | SQL `R9 move bob's remaining 40 from Trip to Flat`, `R9 transfer with no matching expense in target group` | ✅ |
| **R9** A transfer's two sides are soft-deleted (or restored) together; one live side alone would count the debt twice | DB `check_transfer` | SQL `R9 delete only the source repayment …`, `R9 delete only the target expense …`, `R9 delete both sides … together`, `R9 restore only one side …` | ✅ |

## 7. Demo data (testing only)

| Rule | Enforced by | Verified by | Status |
|---|---|---|---|
| With `SEED_DEMO=true`, startup creates demo, alice, bob and carol, plus "Demo group" with all four as members | Backend `app/seed.py` | `test_seed_creates_demo_users_and_group_once` | ✅ |
| Running it again creates nothing new and never changes existing rows (a member who left stays out) | `seed.py` (`ON CONFLICT DO NOTHING`) | `test_seed_creates_demo_users_and_group_once`, `test_seed_does_not_re_add_a_member_who_left` | ✅ |
| Off with `SEED_DEMO=false` | `config.seed_demo`, checked in `main.lifespan` | Checked by hand (the backend started with `SEED_DEMO=false` created nothing) | 🟡 |
