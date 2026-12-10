-- Consistency-rule tests. Normally run through pytest, which builds a fresh
-- database first and reports each case by name:
--   docker compose exec backend pytest -k rule
-- Manual run: needs a database with NO users (the demo seed adds users, so not
-- the dev database). Every line of output should start with PASS. Everything is
-- rolled back at the end. Rule-by-rule map: docs/rules.md

BEGIN;
-- Each test block runs with deferred checks, then SET CONSTRAINTS ALL IMMEDIATE
-- fires them (like a COMMIT would) inside a subtransaction we can catch.

CREATE FUNCTION pg_temp.expect_ok(label TEXT, stmt TEXT) RETURNS void LANGUAGE plpgsql AS $$
BEGIN
    SET CONSTRAINTS ALL DEFERRED;
    EXECUTE stmt;
    SET CONSTRAINTS ALL IMMEDIATE;
    SET CONSTRAINTS ALL DEFERRED;
    RAISE NOTICE 'PASS  %', label;
EXCEPTION WHEN OTHERS THEN
    RAISE NOTICE 'FAIL  % -> unexpected error: %', label, SQLERRM;
END $$;

CREATE FUNCTION pg_temp.expect_fail(label TEXT, stmt TEXT) RETURNS void LANGUAGE plpgsql AS $$
BEGIN
    SET CONSTRAINTS ALL DEFERRED;
    EXECUTE stmt;
    SET CONSTRAINTS ALL IMMEDIATE;
    SET CONSTRAINTS ALL DEFERRED;
    RAISE NOTICE 'FAIL  % -> statement was accepted', label;
EXCEPTION WHEN check_violation OR foreign_key_violation OR unique_violation THEN
    RAISE NOTICE 'PASS  % (rejected: %)', label, SQLERRM;
END $$;

-- fixtures ------------------------------------------------------------------
INSERT INTO currencies (code, name) VALUES ('TWD', 'New Taiwan Dollar'), ('USD', 'US Dollar'), ('JPY', 'Japanese Yen')
    ON CONFLICT (code) DO NOTHING;   -- already there if reference_data.sql was loaded
INSERT INTO users (user_id, user_name, email, password_hash) VALUES
    (1, 'alice', 'a@x.com', 'h'), (2, 'bob', 'b@x.com', 'h'), (3, 'carol', 'c@x.com', 'h'), (4, 'dave', 'd@x.com', 'h');
INSERT INTO groups (group_id, group_name, base_currency, created_by) VALUES
    ('00000000-0000-0000-0000-00000000000a', 'Trip (original)',   'TWD', 1),
    ('00000000-0000-0000-0000-00000000000b', 'Flat (simplified)', 'TWD', 1);
UPDATE groups SET settlement_mode = 'simplified' WHERE group_id = '00000000-0000-0000-0000-00000000000b';
INSERT INTO group_members (group_id, user_id) VALUES
    ('00000000-0000-0000-0000-00000000000a', 1), ('00000000-0000-0000-0000-00000000000a', 2),
    ('00000000-0000-0000-0000-00000000000a', 3),
    ('00000000-0000-0000-0000-00000000000b', 1), ('00000000-0000-0000-0000-00000000000b', 2);

-- R1: totals ---------------------------------------------------------------
SELECT pg_temp.expect_ok('R1 valid expense 300 = 300 paid = 100+100+100 owed', $q$
    INSERT INTO expenses (expense_id, group_id, title, expense_date, currency, amount, split_method, created_by)
    VALUES (1, '00000000-0000-0000-0000-00000000000a', 'Dinner', '2026-11-01', 'TWD', 300, 'equal', 1);
    INSERT INTO expense_payers VALUES (1, 1, 300);
    INSERT INTO expense_splits (expense_id, user_id, owed_amount) VALUES (1,1,100),(1,2,100),(1,3,100);
    INSERT INTO debt_items (debt_id, expense_id, creditor_id, debtor_id, amount) VALUES (1,1,1,2,100),(2,1,1,3,100);
$q$);

SELECT pg_temp.expect_fail('R1 paid 700 for a 1000 expense', $q$
    INSERT INTO expenses (expense_id, group_id, title, expense_date, currency, amount, split_method, created_by)
    VALUES (2, '00000000-0000-0000-0000-00000000000b', 'Rent', '2026-11-01', 'TWD', 1000, 'exact', 1);
    INSERT INTO expense_payers VALUES (2, 1, 700);
    INSERT INTO expense_splits (expense_id, user_id, owed_amount) VALUES (2,1,500),(2,2,500);
$q$);

-- R2: debts must match -----------------------------------------------------
SELECT pg_temp.expect_fail('R2 debt amount does not match splits', $q$
    UPDATE debt_items SET amount = 50 WHERE debt_id = 1;
$q$);

-- R3: membership -----------------------------------------------------------
SELECT pg_temp.expect_fail('R3 non-member (dave) as splitter', $q$
    INSERT INTO expense_splits (expense_id, user_id, owed_amount) VALUES (1, 4, 10);
$q$);

-- currencies: the money columns are NUMERIC(…,2) --------------------------
SELECT pg_temp.expect_fail('currency with 3 decimals would be rounded', $q$
    INSERT INTO currencies (code, name, minor_unit) VALUES ('KWD', 'Kuwaiti Dinar', 3);
$q$);

-- R4: one-way mode switch --------------------------------------------------
SELECT pg_temp.expect_fail('R4 simplified -> original', $q$
    UPDATE groups SET settlement_mode = 'original' WHERE group_id = '00000000-0000-0000-0000-00000000000b';
$q$);

-- R5: mode-specific records ------------------------------------------------
SELECT pg_temp.expect_fail('R5 exchange in original-mode group', $q$
    INSERT INTO exchanges (group_id, user_a_id, user_b_id, from_currency, from_amount, to_currency, to_amount,
                           rate_source, exchange_date, created_by)
    VALUES ('00000000-0000-0000-0000-00000000000a', 1, 2, 'USD', 10, 'TWD', 320, 'manual', '2026-11-02', 1);
$q$);

-- R6 + R7: repayments ------------------------------------------------------
SELECT pg_temp.expect_ok('R6 bob repays 60 of his 100 debt (partial)', $q$
    INSERT INTO repayments (repayment_id, group_id, payer_id, payee_id, currency, amount, repayment_date, created_by)
    VALUES (1, '00000000-0000-0000-0000-00000000000a', 2, 1, 'TWD', 60, '2026-11-03', 2);
    INSERT INTO repayment_allocations VALUES (1, 1, 60, 60);
$q$);

SELECT pg_temp.expect_fail('R6 bob repays 60 more (would total 120 > 100)', $q$
    INSERT INTO repayments (repayment_id, group_id, payer_id, payee_id, currency, amount, repayment_date, created_by)
    VALUES (2, '00000000-0000-0000-0000-00000000000a', 2, 1, 'TWD', 60, '2026-11-03', 2);
    INSERT INTO repayment_allocations VALUES (2, 1, 60, 60);
$q$);

SELECT pg_temp.expect_fail('R6 carol pays toward bob''s debt', $q$
    INSERT INTO repayments (repayment_id, group_id, payer_id, payee_id, currency, amount, repayment_date, created_by)
    VALUES (3, '00000000-0000-0000-0000-00000000000a', 3, 1, 'TWD', 10, '2026-11-03', 3);
    INSERT INTO repayment_allocations VALUES (3, 1, 10, 10);
$q$);

SELECT pg_temp.expect_fail('R7 original-mode repayment with no allocation', $q$
    INSERT INTO repayments (repayment_id, group_id, payer_id, payee_id, currency, amount, repayment_date, created_by)
    VALUES (4, '00000000-0000-0000-0000-00000000000a', 3, 1, 'TWD', 10, '2026-11-03', 3);
$q$);

SELECT pg_temp.expect_ok('R6 cross-currency: carol pays 3 USD for 100 TWD debt', $q$
    INSERT INTO repayments (repayment_id, group_id, payer_id, payee_id, currency, amount, repayment_date, created_by)
    VALUES (5, '00000000-0000-0000-0000-00000000000a', 3, 1, 'USD', 3.12, '2026-11-03', 3);
    INSERT INTO repayment_allocations VALUES (5, 2, 3.12, 100);
$q$);

-- R8: delete guard ---------------------------------------------------------
SELECT pg_temp.expect_fail('R8 soft-delete an expense that has repayments', $q$
    UPDATE expenses SET is_deleted = TRUE WHERE expense_id = 1;
$q$);

-- R10: version bump --------------------------------------------------------
SELECT pg_temp.expect_ok('R10 edit bumps version 1 -> 2', $q$
    UPDATE expenses SET title = 'Dinner (edited)' WHERE expense_id = 1;
    DO $d$ BEGIN
        IF (SELECT version FROM expenses WHERE expense_id = 1) IS DISTINCT FROM 2 THEN RAISE EXCEPTION 'version not bumped'; END IF;
    END $d$;
$q$);

-- R9: cross-group transfer ------------------------------------------------
SELECT pg_temp.expect_ok('R9 move bob''s remaining 40 from Trip to Flat', $q$
    INSERT INTO debt_transfers (transfer_id, source_group_id, target_group_id, debtor_id, creditor_id, created_by)
    VALUES ('00000000-0000-0000-0000-000000000071', '00000000-0000-0000-0000-00000000000a',
            '00000000-0000-0000-0000-00000000000b', 2, 1, 2);
    INSERT INTO repayments (repayment_id, group_id, payer_id, payee_id, currency, amount, repayment_date, transfer_id, created_by)
    VALUES (6, '00000000-0000-0000-0000-00000000000a', 2, 1, 'TWD', 40, '2026-11-04', '00000000-0000-0000-0000-000000000071', 2);
    INSERT INTO repayment_allocations VALUES (6, 1, 40, 40);
    INSERT INTO expenses (expense_id, group_id, title, expense_date, currency, amount, split_method, transfer_id, created_by)
    VALUES (3, '00000000-0000-0000-0000-00000000000b', 'Moved from Trip', '2026-11-04', 'TWD', 40, 'exact',
            '00000000-0000-0000-0000-000000000071', 2);
    INSERT INTO expense_payers VALUES (3, 1, 40);
    INSERT INTO expense_splits (expense_id, user_id, owed_amount) VALUES (3, 2, 40);
$q$);

SELECT pg_temp.expect_fail('R9 transfer with no matching expense in target group', $q$
    INSERT INTO debt_transfers (transfer_id, source_group_id, target_group_id, debtor_id, creditor_id, created_by)
    VALUES ('00000000-0000-0000-0000-000000000072', '00000000-0000-0000-0000-00000000000a',
            '00000000-0000-0000-0000-00000000000b', 2, 1, 2);
$q$);

-- views (run after R9: debt 1 is now fully settled) --------------------------------------------------------------------
SELECT pg_temp.expect_ok('view: debt 1 settled after transfer, debt 2 settled', $q$
    DO $d$ BEGIN
        IF (SELECT status || ':' || remaining FROM v_debt_status WHERE debt_id = 1) IS DISTINCT FROM 'settled:0.00'
        OR (SELECT status FROM v_debt_status WHERE debt_id = 2) IS DISTINCT FROM 'settled' THEN
            RAISE EXCEPTION 'wrong debt status';
        END IF;
    END $d$;
$q$);

-- ═════════════ more cases (added 2026-12-08; see docs/rules.md) ═════════════
-- Extra fixtures: group c (original; alice, bob), group d (original; alice, bob,
-- and carol who has LEFT). IDs 10+ so they don't collide with the cases above.
INSERT INTO groups (group_id, group_name, base_currency, created_by) VALUES
    ('00000000-0000-0000-0000-00000000000c', 'Club (original)', 'TWD', 1),
    ('00000000-0000-0000-0000-00000000000d', 'Old flat (original)', 'TWD', 1);
INSERT INTO group_members (group_id, user_id, left_at) VALUES
    ('00000000-0000-0000-0000-00000000000c', 1, NULL), ('00000000-0000-0000-0000-00000000000c', 2, NULL),
    ('00000000-0000-0000-0000-00000000000d', 1, NULL), ('00000000-0000-0000-0000-00000000000d', 2, NULL),
    ('00000000-0000-0000-0000-00000000000d', 3, now());
-- Cases above insert explicit ids, so move the serials past them: otherwise an
-- insert without an id hits a duplicate key and an expect_fail passes for the wrong reason.
SELECT setval('expenses_expense_id_seq', 1000), setval('debt_items_debt_id_seq', 1000),
       setval('repayments_repayment_id_seq', 1000), setval('exchanges_exchange_id_seq', 1000);

-- R1 (other side): owed total wrong
SELECT pg_temp.expect_fail('R1 owed 100+150 = 250 for a 300 expense', $q$
    INSERT INTO expenses (expense_id, group_id, title, expense_date, currency, amount, split_method, created_by)
    VALUES (10, '00000000-0000-0000-0000-00000000000c', 'Bad split', '2026-11-05', 'TWD', 300, 'exact', 1);
    INSERT INTO expense_payers VALUES (10, 1, 300);
    INSERT INTO expense_splits (expense_id, user_id, owed_amount) VALUES (10,1,100),(10,2,150);
    INSERT INTO debt_items (expense_id, creditor_id, debtor_id, amount) VALUES (10,1,2,150);
$q$);

-- R3: every kind of party, and members who left (decision D5)
SELECT pg_temp.expect_fail('R3 non-member (dave) as payer', $q$
    INSERT INTO expenses (expense_id, group_id, title, expense_date, currency, amount, split_method, created_by)
    VALUES (11, '00000000-0000-0000-0000-00000000000c', 'X', '2026-11-05', 'TWD', 10, 'exact', 1);
    INSERT INTO expense_payers VALUES (11, 4, 10);
$q$);

SELECT pg_temp.expect_fail('R3 member who left (carol) as splitter', $q$
    INSERT INTO expenses (expense_id, group_id, title, expense_date, currency, amount, split_method, created_by)
    VALUES (12, '00000000-0000-0000-0000-00000000000d', 'X', '2026-11-05', 'TWD', 20, 'equal', 1);
    INSERT INTO expense_payers VALUES (12, 1, 20);
    INSERT INTO expense_splits (expense_id, user_id, owed_amount) VALUES (12,1,10),(12,3,10);
$q$);

SELECT pg_temp.expect_fail('R3 member who left (carol) as repayment payer', $q$
    INSERT INTO repayments (group_id, payer_id, payee_id, currency, amount, repayment_date, created_by)
    VALUES ('00000000-0000-0000-0000-00000000000d', 3, 1, 'TWD', 10, '2026-11-05', 1);
$q$);

SELECT pg_temp.expect_fail('R3 non-member (carol) in an exchange', $q$
    INSERT INTO exchanges (group_id, user_a_id, user_b_id, from_currency, from_amount, to_currency, to_amount,
                           rate_source, exchange_date, created_by)
    VALUES ('00000000-0000-0000-0000-00000000000b', 1, 3, 'USD', 10, 'TWD', 320, 'manual', '2026-11-05', 1);
$q$);

-- R4: switching records the time
SELECT pg_temp.expect_ok('R4 original -> simplified sets mode_switched_at', $q$
    DO $d$ BEGIN
        IF (SELECT mode_switched_at FROM groups WHERE group_id = '00000000-0000-0000-0000-00000000000b') IS NULL
        THEN RAISE EXCEPTION 'mode_switched_at not set'; END IF;
    END $d$;
$q$);

-- R5: the other mode-specific records
SELECT pg_temp.expect_fail('R5 debt item in a simplified-mode group', $q$
    INSERT INTO debt_items (expense_id, creditor_id, debtor_id, amount) VALUES (3, 1, 2, 40);
$q$);

SELECT pg_temp.expect_fail('R5 allocation from a simplified-mode repayment', $q$
    INSERT INTO repayments (repayment_id, group_id, payer_id, payee_id, currency, amount, repayment_date, created_by)
    VALUES (10, '00000000-0000-0000-0000-00000000000b', 2, 1, 'TWD', 10, '2026-11-05', 2);
    INSERT INTO repayment_allocations VALUES (10, 1, 10, 10);
$q$);

SELECT pg_temp.expect_ok('R5 exchange in a simplified-mode group is allowed', $q$
    INSERT INTO exchanges (group_id, user_a_id, user_b_id, from_currency, from_amount, to_currency, to_amount,
                           rate_source, exchange_date, created_by)
    VALUES ('00000000-0000-0000-0000-00000000000b', 1, 2, 'USD', 10, 'TWD', 320, 'manual', '2026-11-05', 1);
$q$);

-- R6: debt from another group
SELECT pg_temp.expect_fail('R6 repayment in Club settles a debt from Trip', $q$
    INSERT INTO repayments (repayment_id, group_id, payer_id, payee_id, currency, amount, repayment_date, created_by)
    VALUES (11, '00000000-0000-0000-0000-00000000000c', 2, 1, 'TWD', 10, '2026-11-05', 2);
    INSERT INTO repayment_allocations VALUES (11, 1, 10, 10);
$q$);

-- R8: allowed again once the repayment is deleted
SELECT pg_temp.expect_ok('R8 delete expense after its repayment is soft-deleted', $q$
    INSERT INTO expenses (expense_id, group_id, title, expense_date, currency, amount, split_method, created_by)
    VALUES (20, '00000000-0000-0000-0000-00000000000c', 'Lunch', '2026-11-06', 'TWD', 100, 'equal', 1);
    INSERT INTO expense_payers VALUES (20, 1, 100);
    INSERT INTO expense_splits (expense_id, user_id, owed_amount) VALUES (20,1,50),(20,2,50);
    INSERT INTO debt_items (debt_id, expense_id, creditor_id, debtor_id, amount) VALUES (20, 20, 1, 2, 50);
    INSERT INTO repayments (repayment_id, group_id, payer_id, payee_id, currency, amount, repayment_date, created_by)
    VALUES (20, '00000000-0000-0000-0000-00000000000c', 2, 1, 'TWD', 50, '2026-11-06', 2);
    INSERT INTO repayment_allocations VALUES (20, 20, 50, 50);
    SET CONSTRAINTS ALL IMMEDIATE;
    UPDATE repayments SET is_deleted = TRUE WHERE repayment_id = 20;
    UPDATE expenses   SET is_deleted = TRUE WHERE expense_id = 20;
$q$);

-- Restoring a soft-deleted repayment must not over-pay (trigger repayment_restore -> R6)
SELECT pg_temp.expect_ok('restore setup: debt 21 paid by 21, 21 deleted, paid again by 22', $q$
    INSERT INTO expenses (expense_id, group_id, title, expense_date, currency, amount, split_method, created_by)
    VALUES (21, '00000000-0000-0000-0000-00000000000c', 'Taxi', '2026-11-06', 'TWD', 100, 'equal', 1);
    INSERT INTO expense_payers VALUES (21, 1, 100);
    INSERT INTO expense_splits (expense_id, user_id, owed_amount) VALUES (21,1,50),(21,2,50);
    INSERT INTO debt_items (debt_id, expense_id, creditor_id, debtor_id, amount) VALUES (21, 21, 1, 2, 50);
    INSERT INTO repayments (repayment_id, group_id, payer_id, payee_id, currency, amount, repayment_date, created_by)
    VALUES (21, '00000000-0000-0000-0000-00000000000c', 2, 1, 'TWD', 50, '2026-11-06', 2);
    INSERT INTO repayment_allocations VALUES (21, 21, 50, 50);
    SET CONSTRAINTS ALL IMMEDIATE;
    UPDATE repayments SET is_deleted = TRUE WHERE repayment_id = 21;
    SET CONSTRAINTS ALL DEFERRED;
    INSERT INTO repayments (repayment_id, group_id, payer_id, payee_id, currency, amount, repayment_date, created_by)
    VALUES (22, '00000000-0000-0000-0000-00000000000c', 2, 1, 'TWD', 50, '2026-11-06', 2);
    INSERT INTO repayment_allocations VALUES (22, 21, 50, 50);
$q$);

SELECT pg_temp.expect_fail('restore a deleted repayment that would over-pay its debt', $q$
    UPDATE repayments SET is_deleted = FALSE WHERE repayment_id = 21;
$q$);

-- v_debt_status: partial, and deleted expenses drop out
SELECT pg_temp.expect_ok('view: 20 of 50 paid -> partial, remaining 30; deleted expense hidden', $q$
    INSERT INTO expenses (expense_id, group_id, title, expense_date, currency, amount, split_method, created_by)
    VALUES (23, '00000000-0000-0000-0000-00000000000c', 'Snacks', '2026-11-07', 'TWD', 100, 'equal', 1);
    INSERT INTO expense_payers VALUES (23, 1, 100);
    INSERT INTO expense_splits (expense_id, user_id, owed_amount) VALUES (23,1,50),(23,2,50);
    INSERT INTO debt_items (debt_id, expense_id, creditor_id, debtor_id, amount) VALUES (23, 23, 1, 2, 50);
    INSERT INTO repayments (repayment_id, group_id, payer_id, payee_id, currency, amount, repayment_date, created_by)
    VALUES (23, '00000000-0000-0000-0000-00000000000c', 2, 1, 'TWD', 20, '2026-11-07', 2);
    INSERT INTO repayment_allocations VALUES (23, 23, 20, 20);
    SET CONSTRAINTS ALL IMMEDIATE;
    DO $d$ BEGIN
        IF (SELECT status || ':' || remaining FROM v_debt_status WHERE debt_id = 23) IS DISTINCT FROM 'partial:30.00'
        THEN RAISE EXCEPTION 'debt 23 should be partial:30.00'; END IF;
        IF EXISTS (SELECT 1 FROM v_debt_status WHERE debt_id = 20)
        THEN RAISE EXCEPTION 'debt of deleted expense 20 still listed'; END IF;
    END $d$;
$q$);

-- Single-row CHECK constraints (schema.sql)
SELECT pg_temp.expect_fail('CHECK debt creditor = debtor', $q$
    INSERT INTO debt_items (expense_id, creditor_id, debtor_id, amount) VALUES (1, 1, 1, 10);
$q$);
SELECT pg_temp.expect_fail('CHECK repayment payer = payee', $q$
    INSERT INTO repayments (group_id, payer_id, payee_id, currency, amount, repayment_date, created_by)
    VALUES ('00000000-0000-0000-0000-00000000000b', 1, 1, 'TWD', 10, '2026-11-05', 1);
$q$);
SELECT pg_temp.expect_fail('CHECK exchange from = to currency', $q$
    INSERT INTO exchanges (group_id, user_a_id, user_b_id, from_currency, from_amount, to_currency, to_amount,
                           rate_source, exchange_date, created_by)
    VALUES ('00000000-0000-0000-0000-00000000000b', 1, 2, 'TWD', 10, 'TWD', 10, 'manual', '2026-11-05', 1);
$q$);
SELECT pg_temp.expect_fail('CHECK exchange user_a = user_b', $q$
    INSERT INTO exchanges (group_id, user_a_id, user_b_id, from_currency, from_amount, to_currency, to_amount,
                           rate_source, exchange_date, created_by)
    VALUES ('00000000-0000-0000-0000-00000000000b', 1, 1, 'USD', 10, 'TWD', 320, 'manual', '2026-11-05', 1);
$q$);
SELECT pg_temp.expect_fail('CHECK split_method outside {equal, ratio, exact}', $q$
    INSERT INTO expenses (group_id, title, expense_date, currency, amount, split_method, created_by)
    VALUES ('00000000-0000-0000-0000-00000000000c', 'X', '2026-11-05', 'TWD', 10, 'random', 1);
$q$);
SELECT pg_temp.expect_fail('CHECK expense amount 0', $q$
    INSERT INTO expenses (group_id, title, expense_date, currency, amount, split_method, created_by)
    VALUES ('00000000-0000-0000-0000-00000000000c', 'X', '2026-11-05', 'TWD', 0, 'equal', 1);
$q$);
SELECT pg_temp.expect_fail('CHECK left_at before joined_at', $q$
    UPDATE group_members SET left_at = joined_at - interval '1 day'
    WHERE group_id = '00000000-0000-0000-0000-00000000000c' AND user_id = 2;
$q$);
SELECT pg_temp.expect_fail('FK expense in a currency that does not exist', $q$
    INSERT INTO expenses (group_id, title, expense_date, currency, amount, split_method, created_by)
    VALUES ('00000000-0000-0000-0000-00000000000c', 'X', '2026-11-05', 'XXX', 10, 'equal', 1);
$q$);

-- Audit fixes (2026-12-08) ----------------------------------------------------
SELECT pg_temp.expect_fail('R6 repay a debt whose expense is deleted', $q$
    INSERT INTO expenses (expense_id, group_id, title, expense_date, currency, amount, split_method, created_by)
    VALUES (30, '00000000-0000-0000-0000-00000000000c', 'Cancelled', '2026-11-08', 'TWD', 100, 'equal', 1);
    INSERT INTO expense_payers VALUES (30, 1, 100);
    INSERT INTO expense_splits (expense_id, user_id, owed_amount) VALUES (30,1,50),(30,2,50);
    INSERT INTO debt_items (debt_id, expense_id, creditor_id, debtor_id, amount) VALUES (30, 30, 1, 2, 50);
    SET CONSTRAINTS ALL IMMEDIATE;
    UPDATE expenses SET is_deleted = TRUE WHERE expense_id = 30;
    SET CONSTRAINTS ALL DEFERRED;
    INSERT INTO repayments (repayment_id, group_id, payer_id, payee_id, currency, amount, repayment_date, created_by)
    VALUES (30, '00000000-0000-0000-0000-00000000000c', 2, 1, 'TWD', 50, '2026-11-08', 2);
    INSERT INTO repayment_allocations VALUES (30, 30, 50, 50);
$q$);

-- transfer ...71 (repayment 6 in Trip, expense 3 in Flat) is live here
SELECT pg_temp.expect_fail('R9 delete only the source repayment of a transfer', $q$
    UPDATE repayments SET is_deleted = TRUE WHERE repayment_id = 6;
$q$);
SELECT pg_temp.expect_fail('R9 delete only the target expense of a transfer', $q$
    UPDATE expenses SET is_deleted = TRUE WHERE expense_id = 3;
$q$);
SELECT pg_temp.expect_ok('R9 delete both sides of a transfer together', $q$
    UPDATE repayments SET is_deleted = TRUE WHERE repayment_id = 6;
    UPDATE expenses   SET is_deleted = TRUE WHERE expense_id = 3;
$q$);
SELECT pg_temp.expect_fail('R9 restore only one side of a deleted transfer', $q$
    UPDATE repayments SET is_deleted = FALSE WHERE repayment_id = 6;
$q$);

ROLLBACK;
