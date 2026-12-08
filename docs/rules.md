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

**Status** column: ✅ enforced and tested · 🟡 enforced and documented, but no test yet · ⏳ planned (endpoint not built yet).
"DB" means PostgreSQL itself refuses the bad write, whatever the backend does. The rule numbers R1–R10 match the proposal's table 帳務一致性規則.

## 1. Accounts and roles (proposal 1.1, 1.2.5)

| Rule | Enforced by | Verified by | Status |
|---|---|---|---|
| Email is unique, case-insensitive | DB `UNIQUE(email)` + backend lower-cases it; returns 409 | `test_register_duplicate_email_any_case` | ✅ |
| Valid email, name 1–30 chars, password ≥ 8 chars | Backend `schemas.RegisterIn` (422) | `test_register_rejects_bad_input` | ✅ |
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
| Leaving keeps the member's records and balances. The membership row stays, with `left_at` set | Backend `routers/groups.leave_group` (no delete) | `test_leave_keeps_membership_row_and_history` | ✅ |
| Re-joining reopens the membership: `left_at` is cleared and `joined_at` restarts; the earlier period stays in the history | Backend `join_group` | `test_rejoin_after_leaving` | ✅ |
| `left_at ≥ joined_at` | DB CHECK | SQL `CHECK left_at before joined_at` | ✅ |
| All members have the same permissions (no admin role inside a group) | By design: endpoints only check membership (`require_member`) | — (no role column exists) | 🟡 |
| **R3** Payers, splitters, repayment parties and exchange parties must be **current** members. Members who left can't be added to new records (D5) | DB triggers `payer_is_member`, `splitter_is_member`, `repayment_parties_are_members`, `exchange_checks` | SQL `R3 non-member (dave) as splitter`, `R3 non-member (dave) as payer`, `R3 member who left (carol) as splitter`, `R3 member who left (carol) as repayment payer`, `R3 non-member (carol) in an exchange` | ✅ |
| **R4** The mode can only go original → simplified, never back | DB trigger `group_mode_one_way` | SQL `R4 simplified -> original` | ✅ |
| **R4** The switch time is recorded in `mode_switched_at` | DB trigger `group_mode_one_way` | SQL `R4 original -> simplified sets mode_switched_at` | ✅ |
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
| **D1** An expense with repayments only accepts non-money edits (title, date, category, notes) | Backend `routers/expenses.update_expense`; DB FK RESTRICT on `repayment_allocations.debt_id` as safety net | — | ⏳ |
| **R8** An expense with (non-deleted) repayments can't be deleted; once those repayments are deleted, it can | DB trigger `expense_delete_guard` | SQL `R8 soft-delete an expense that has repayments`, `R8 delete expense after its repayment is soft-deleted` | ✅ |
| Split amounts are exact to the cent (leftover cents go to the largest remainders) | Backend `services/settlement.compute_splits` | — | ⏳ (unit tests with step 1) |
| Debt generation | Backend `services/settlement.generate_debts` | — | ⏳ |

## 4. Repayments and exchanges (proposal 1.2.2)

| Rule | Enforced by | Verified by | Status |
|---|---|---|---|
| A repayment's payer ≠ payee | DB CHECK | SQL `CHECK repayment payer = payee` | ✅ |
| One repayment can settle several debts, or part of one | DB table `repayment_allocations` | SQL `R6 bob repays 60 of his 100 debt (partial)` | ✅ |
| **R6** Payer = the debt's debtor, payee = its creditor | DB trigger `allocation_checks` | SQL `R6 carol pays toward bob's debt` | ✅ |
| **R6** The repayment and the debt are in the same group | DB trigger `allocation_checks` | SQL `R6 repayment in Club settles a debt from Trip` | ✅ |
| **R6** Σ settled ≤ debt amount, safe under concurrent repayments (`SELECT … FOR UPDATE` on the debt) | DB trigger `allocation_checks` | SQL `R6 bob repays 60 more (would total 120 > 100)`; concurrency test ⏳ (step 3) | ✅ / ⏳ |
| Cross-currency repayment: paid (repayment currency) and applied (debt currency) are stored; rate = applied / paid | DB columns `paid_amount`, `applied_amount` | SQL `R6 cross-currency: carol pays 3 USD for 100 TWD debt` | ✅ |
| Same currency → paid = applied (M6) | Backend repayment endpoint | — | ⏳ |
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
| **D2** Balances come from unpaid debts (original mode, and pre-switch records in simplified mode) | New view (planned) | — | ⏳ |
| **D3** Suggestions per currency | Backend `services/settlement.suggest_repayments` | — | ⏳ |

## 6. Change history, concurrency, transfers (proposal 1.2.3, 1.2.4)

| Rule | Enforced by | Verified by | Status |
|---|---|---|---|
| Every change is logged (who, what, when) in the same transaction as the change | Backend `services/audit.write_audit`, called by each write endpoint | `test_create_group_makes_creator_a_member_and_logs_it`, `test_join_by_id_without_approval`, `test_leave_keeps_membership_row_and_history` (group, join, leave). The other entity types follow as their endpoints are built ⏳ | ✅ / ⏳ |
| One request = one transaction: everything is written, or nothing | Backend `db.get_conn` (commit on success, rollback on error) | Indirectly, by every deferred-rule test | 🟡 |
| Delete = soft delete (`is_deleted`), nothing is hard-deleted | DB: FKs are RESTRICT; endpoints set `is_deleted` | — | ⏳ |
| **R10** Every update bumps `version` and `updated_at` | DB triggers `*_version` | SQL `R10 edit bumps version 1 -> 2` | ✅ |
| Concurrent edits: the second save gets 409 ("edited by someone else") | Backend `UPDATE … WHERE version = %s` | — | ⏳ (step 2) |
| **R9** A cross-group transfer has exactly one repayment in the source group and one expense in the target group, with the right people (at COMMIT) | DB constraint triggers `transfer_*_consistency` | SQL `R9 move bob's remaining 40 from Trip to Flat`, `R9 transfer with no matching expense in target group` | ✅ |

## 7. Demo data (testing only)

| Rule | Enforced by | Verified by | Status |
|---|---|---|---|
| With `SEED_DEMO=true`, startup creates demo, alice, bob and carol, plus "Demo group" with all four as members | Backend `app/seed.py` | `test_seed_creates_demo_users_and_group_once` | ✅ |
| Running it again creates nothing new and never changes existing rows (a member who left stays out) | `seed.py` (`ON CONFLICT DO NOTHING`) | `test_seed_creates_demo_users_and_group_once`, `test_seed_does_not_re_add_a_member_who_left` | ✅ |
| Off with `SEED_DEMO=false` | `config.seed_demo`, checked in `main.lifespan` | Checked by hand (the backend started with `SEED_DEMO=false` created nothing) | 🟡 |
