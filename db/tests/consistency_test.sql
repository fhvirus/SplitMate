-- Consistency-rule tests. Run on a database with NO users yet (fresh `docker compose up`):
--   docker compose exec -T postgres psql -U splitmate -d splitmate < db/tests/consistency_test.sql
-- Every line of output should start with PASS. Everything is rolled back at the end.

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

ROLLBACK;
