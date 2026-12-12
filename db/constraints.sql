-- SplitMate accounting-consistency rules (帳務一致性)
-- Run after schema.sql.
--
-- Rules that span several rows/tables can't be CHECK constraints, so they are
-- triggers. Rules that only hold once a whole record is written (e.g. an
-- expense AND all its payers AND all its splits) are DEFERRABLE INITIALLY
-- DEFERRED constraint triggers: they run at COMMIT, so the app can insert the
-- rows in any order inside one transaction, and a broken transaction rolls back.
--
--   R1  expense: Σ paid_amount = Σ owed_amount = amount              (deferred)
--   R2  original-mode expense: debt_items match (paid - owed) per user (deferred)
--   R3  payers/splitters/repayment/exchange users are current members
--   R4  settlement mode only goes original -> simplified
--   R5  debt_items & allocations only in original mode; exchanges only in simplified
--   R6  allocation: payer = debtor, payee = creditor, same group, expense
--       not deleted, Σ applied ≤ debt amount (row locks => safe under concurrency)
--   R7  original-mode repayment: Σ allocation paid_amount = amount   (deferred)
--   R8  a paid debt's expense can't be soft-deleted
--   R9  debt transfer: one repayment in source + one expense in target,
--       with the right people on each side; deleted only together    (deferred)
--   R10 updated_at / version bumped on every update (optimistic locking)
--   R11 a member can leave only with a zero balance in every currency
--       (original mode: and no unpaid debt owed by or to them)

BEGIN;

-- ─────────────────────────── helpers ────────────────────────────────────────

CREATE FUNCTION assert_member(p_group UUID, p_user BIGINT) RETURNS void
LANGUAGE plpgsql AS $$
BEGIN
    -- FOR SHARE: a concurrent leave waits for us, or we wait for it and then
    -- see left_at set. A plain read would let both commit.
    PERFORM 1 FROM group_members
    WHERE group_id = p_group AND user_id = p_user AND left_at IS NULL FOR SHARE;
    IF NOT FOUND THEN
        -- Shown to the user as-is (422), so name the person and say what's blocked.
        RAISE EXCEPTION '% is not a current member of this group: records with them can''t be added, deleted or change amounts',
              COALESCE((SELECT user_name FROM users WHERE user_id = p_user), 'user ' || p_user)
              USING ERRCODE = 'check_violation';
    END IF;
END $$;

-- FOR SHARE: a concurrent mode switch waits for us, or we wait for it and then
-- see the new mode (R4/R5). Not STABLE: Postgres forbids row locks there.
CREATE FUNCTION group_mode(p_group UUID) RETURNS VARCHAR
LANGUAGE sql AS $$
    SELECT settlement_mode FROM groups WHERE group_id = p_group FOR SHARE
$$;

-- ─────────────────────────── R1 + R2: expense totals & debts ────────────────

CREATE FUNCTION check_expense(p_expense BIGINT) RETURNS void
LANGUAGE plpgsql AS $$
DECLARE
    e         expenses%ROWTYPE;
    v_paid    NUMERIC;
    v_owed    NUMERIC;
    v_bad     BIGINT;
BEGIN
    SELECT * INTO e FROM expenses WHERE expense_id = p_expense;
    IF NOT FOUND OR e.is_deleted THEN
        RETURN;
    END IF;

    -- R1
    SELECT COALESCE(SUM(paid_amount), 0) INTO v_paid FROM expense_payers WHERE expense_id = p_expense;
    SELECT COALESCE(SUM(owed_amount), 0) INTO v_owed FROM expense_splits WHERE expense_id = p_expense;
    IF v_paid <> e.amount OR v_owed <> e.amount THEN
        RAISE EXCEPTION 'expense %: amount=%, sum paid=%, sum owed=% (must all be equal)',
              p_expense, e.amount, v_paid, v_owed USING ERRCODE = 'check_violation';
    END IF;

    -- R2: in original mode, each user's net (paid - owed) must equal
    --     (debts owed TO them) - (debts owed BY them) for this expense.
    IF group_mode(e.group_id) = 'original' THEN
        SELECT u.user_id INTO v_bad
        FROM (
            SELECT user_id,  paid_amount AS net FROM expense_payers WHERE expense_id = p_expense
            UNION ALL
            SELECT user_id, -owed_amount        FROM expense_splits WHERE expense_id = p_expense
            UNION ALL
            SELECT creditor_id, -amount         FROM debt_items     WHERE expense_id = p_expense
            UNION ALL
            SELECT debtor_id,    amount         FROM debt_items     WHERE expense_id = p_expense
        ) u
        GROUP BY u.user_id
        HAVING SUM(u.net) <> 0
        LIMIT 1;
        IF FOUND THEN
            RAISE EXCEPTION 'expense %: debt_items do not match payers/splits for user %',
                  p_expense, v_bad USING ERRCODE = 'check_violation';
        END IF;
    END IF;
END $$;

CREATE FUNCTION trg_check_expense() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        PERFORM check_expense(OLD.expense_id);
    ELSE
        PERFORM check_expense(NEW.expense_id);
    END IF;
    RETURN NULL;
END $$;

CREATE CONSTRAINT TRIGGER expense_consistency
    AFTER INSERT OR UPDATE ON expenses
    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION trg_check_expense();
CREATE CONSTRAINT TRIGGER expense_payers_consistency
    AFTER INSERT OR UPDATE OR DELETE ON expense_payers
    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION trg_check_expense();
CREATE CONSTRAINT TRIGGER expense_splits_consistency
    AFTER INSERT OR UPDATE OR DELETE ON expense_splits
    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION trg_check_expense();
CREATE CONSTRAINT TRIGGER debt_items_consistency
    AFTER INSERT OR UPDATE OR DELETE ON debt_items
    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION trg_check_expense();

-- ─────────────────────────── R3: membership ─────────────────────────────────

CREATE FUNCTION trg_member_expense_party() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    PERFORM assert_member((SELECT group_id FROM expenses WHERE expense_id = NEW.expense_id),
                          NEW.user_id);
    RETURN NEW;
END $$;

CREATE TRIGGER payer_is_member  BEFORE INSERT OR UPDATE OF user_id ON expense_payers
    FOR EACH ROW EXECUTE FUNCTION trg_member_expense_party();
CREATE TRIGGER splitter_is_member BEFORE INSERT OR UPDATE OF user_id ON expense_splits
    FOR EACH ROW EXECUTE FUNCTION trg_member_expense_party();

CREATE FUNCTION trg_member_repayment() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    -- UPDATE OF fires even when the columns are only re-set to the same values
    -- (e.g. a notes edit); a member who has since left must not block that.
    -- A change of money or a (un)delete moves both balances, so it needs both
    -- people still in the group: someone who left could never settle it (R11).
    IF TG_OP = 'UPDATE' AND (NEW.group_id, NEW.payer_id, NEW.payee_id, NEW.currency, NEW.amount, NEW.is_deleted)
                            IS NOT DISTINCT FROM
                            (OLD.group_id, OLD.payer_id, OLD.payee_id, OLD.currency, OLD.amount, OLD.is_deleted) THEN
        RETURN NEW;
    END IF;
    PERFORM assert_member(NEW.group_id, NEW.payer_id);
    PERFORM assert_member(NEW.group_id, NEW.payee_id);
    RETURN NEW;
END $$;

CREATE TRIGGER repayment_parties_are_members
    BEFORE INSERT OR UPDATE OF group_id, payer_id, payee_id, currency, amount, is_deleted ON repayments
    FOR EACH ROW EXECUTE FUNCTION trg_member_repayment();

-- ─────────────────────────── R4: one-way mode switch ────────────────────────

CREATE FUNCTION trg_group_mode() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF OLD.settlement_mode = 'simplified' AND NEW.settlement_mode = 'original' THEN
        RAISE EXCEPTION 'group %: cannot switch from simplified back to original', OLD.group_id
              USING ERRCODE = 'check_violation';
    END IF;
    IF OLD.settlement_mode = 'original' AND NEW.settlement_mode = 'simplified' THEN
        NEW.mode_switched_at := now();
    END IF;
    RETURN NEW;
END $$;

CREATE TRIGGER group_mode_one_way BEFORE UPDATE OF settlement_mode ON groups
    FOR EACH ROW EXECUTE FUNCTION trg_group_mode();

-- ─────────────────────────── R5: records allowed per mode ───────────────────

CREATE FUNCTION trg_debt_original_only() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF group_mode((SELECT group_id FROM expenses WHERE expense_id = NEW.expense_id)) <> 'original' THEN
        RAISE EXCEPTION 'debt_items are only created in original-mode groups'
              USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END $$;

CREATE TRIGGER debt_original_only BEFORE INSERT ON debt_items
    FOR EACH ROW EXECUTE FUNCTION trg_debt_original_only();

CREATE FUNCTION trg_exchange_checks() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'UPDATE' AND (NEW.group_id, NEW.user_a_id, NEW.user_b_id, NEW.from_currency, NEW.from_amount,
                             NEW.to_currency, NEW.to_amount, NEW.is_deleted)
                            IS NOT DISTINCT FROM
                            (OLD.group_id, OLD.user_a_id, OLD.user_b_id, OLD.from_currency, OLD.from_amount,
                             OLD.to_currency, OLD.to_amount, OLD.is_deleted) THEN
        RETURN NEW;  -- same as trg_member_repayment
    END IF;
    IF group_mode(NEW.group_id) <> 'simplified' THEN
        RAISE EXCEPTION 'exchanges are only allowed in simplified-mode groups'
              USING ERRCODE = 'check_violation';
    END IF;
    PERFORM assert_member(NEW.group_id, NEW.user_a_id);
    PERFORM assert_member(NEW.group_id, NEW.user_b_id);
    RETURN NEW;
END $$;

CREATE TRIGGER exchange_checks
    BEFORE INSERT OR UPDATE OF group_id, user_a_id, user_b_id, from_currency, from_amount,
                               to_currency, to_amount, is_deleted ON exchanges
    FOR EACH ROW EXECUTE FUNCTION trg_exchange_checks();

-- ─────────────────────────── R6: allocations ────────────────────────────────

CREATE FUNCTION trg_allocation_checks() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    r        repayments%ROWTYPE;
    d        debt_items%ROWTYPE;
    d_group  UUID;
    d_gone   BOOLEAN;
    v_used   NUMERIC;
BEGIN
    SELECT * INTO r FROM repayments WHERE repayment_id = NEW.repayment_id;

    -- Locks, always expense first, then debt (the same order as an expense
    -- edit, which locks the expense and then replaces its debts; the
    -- opposite order could deadlock):
    --  * FOR SHARE on the expense: a concurrent edit/soft-delete of it waits
    --    for us (then sees this allocation), or we wait for it (then we see
    --    is_deleted, or that the debt is gone).
    --  * FOR UPDATE on the debt: two concurrent repayments of the same debt
    --    run one after the other, so the sum below can't be stale (no over-payment).
    SELECT group_id, is_deleted INTO d_group, d_gone FROM expenses
    WHERE expense_id = (SELECT expense_id FROM debt_items WHERE debt_id = NEW.debt_id) FOR SHARE;
    SELECT * INTO d FROM debt_items WHERE debt_id = NEW.debt_id FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'debt % does not exist (its expense may have been edited)', NEW.debt_id
              USING ERRCODE = 'check_violation';
    END IF;

    -- Only NEW allocations need an original-mode group. Re-checks of existing
    -- ones (UPDATE, e.g. restoring a repayment after the group switched to
    -- simplified) must still pass, or old history could never be restored.
    IF TG_OP = 'INSERT' AND group_mode(r.group_id) <> 'original' THEN
        RAISE EXCEPTION 'allocations are only used in original-mode groups'
              USING ERRCODE = 'check_violation';
    END IF;
    IF d_gone THEN
        RAISE EXCEPTION 'debt %: its expense % is deleted', d.debt_id, d.expense_id
              USING ERRCODE = 'check_violation';
    END IF;
    IF d_group <> r.group_id THEN
        RAISE EXCEPTION 'repayment % and debt % are in different groups', r.repayment_id, d.debt_id
              USING ERRCODE = 'check_violation';
    END IF;
    IF r.payer_id <> d.debtor_id OR r.payee_id <> d.creditor_id THEN
        RAISE EXCEPTION 'repayment % (payer %, payee %) does not match debt % (debtor %, creditor %)',
              r.repayment_id, r.payer_id, r.payee_id, d.debt_id, d.debtor_id, d.creditor_id
              USING ERRCODE = 'check_violation';
    END IF;

    SELECT COALESCE(SUM(a.applied_amount), 0) INTO v_used
    FROM repayment_allocations a
    JOIN repayments rp ON rp.repayment_id = a.repayment_id
    WHERE a.debt_id = NEW.debt_id
      AND NOT rp.is_deleted
      AND NOT (a.repayment_id = NEW.repayment_id AND a.debt_id = NEW.debt_id);

    IF v_used + NEW.applied_amount > d.amount THEN
        RAISE EXCEPTION 'debt %: already settled %, cannot apply % more (debt amount %)',
              d.debt_id, v_used, NEW.applied_amount, d.amount USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END $$;

CREATE TRIGGER allocation_checks BEFORE INSERT OR UPDATE ON repayment_allocations
    FOR EACH ROW EXECUTE FUNCTION trg_allocation_checks();

-- ─────────────────────────── R7: original-mode repayment fully allocated ────

CREATE FUNCTION check_repayment(p_repayment BIGINT) RETURNS void
LANGUAGE plpgsql AS $$
DECLARE
    r       repayments%ROWTYPE;
    v_alloc NUMERIC;
BEGIN
    SELECT * INTO r FROM repayments WHERE repayment_id = p_repayment;
    IF NOT FOUND OR r.is_deleted OR group_mode(r.group_id) <> 'original' THEN
        RETURN;
    END IF;
    SELECT COALESCE(SUM(paid_amount), 0) INTO v_alloc
    FROM repayment_allocations WHERE repayment_id = p_repayment;
    IF v_alloc <> r.amount THEN
        RAISE EXCEPTION 'repayment %: amount % but allocations sum to %', p_repayment, r.amount, v_alloc
              USING ERRCODE = 'check_violation';
    END IF;
END $$;

CREATE FUNCTION trg_check_repayment() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        PERFORM check_repayment(OLD.repayment_id);
    ELSE
        PERFORM check_repayment(NEW.repayment_id);
    END IF;
    RETURN NULL;
END $$;

CREATE CONSTRAINT TRIGGER repayment_consistency
    AFTER INSERT OR UPDATE ON repayments
    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION trg_check_repayment();
CREATE CONSTRAINT TRIGGER allocation_consistency
    AFTER INSERT OR UPDATE OR DELETE ON repayment_allocations
    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION trg_check_repayment();

-- Restoring a soft-deleted repayment must not over-pay its debts.
CREATE FUNCTION trg_repayment_restore() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF OLD.is_deleted AND NOT NEW.is_deleted THEN
        -- re-run R6 for each allocation (touching the row fires the trigger)
        UPDATE repayment_allocations SET applied_amount = applied_amount
        WHERE repayment_id = NEW.repayment_id;
    END IF;
    RETURN NEW;
END $$;

CREATE TRIGGER repayment_restore AFTER UPDATE OF is_deleted ON repayments
    FOR EACH ROW EXECUTE FUNCTION trg_repayment_restore();

-- ─────────────────────────── R8: no deleting paid expenses ──────────────────

CREATE FUNCTION trg_expense_delete_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    u BIGINT;
BEGIN
    -- R3: (un)deleting moves the balance of everyone whose paid <> owed on the
    -- expense, so they must still be in the group (someone who left could never
    -- settle it). Who paid exactly their share isn't affected and isn't checked.
    -- assert_member locks their membership rows, so a concurrent leave waits (R11).
    IF NEW.is_deleted IS DISTINCT FROM OLD.is_deleted THEN
        FOR u IN SELECT user_id FROM (
                     SELECT user_id, paid_amount AS delta FROM expense_payers WHERE expense_id = NEW.expense_id
                     UNION ALL
                     SELECT user_id, -owed_amount FROM expense_splits WHERE expense_id = NEW.expense_id) x
                 GROUP BY user_id HAVING SUM(delta) <> 0
                 ORDER BY user_id LOOP
            PERFORM assert_member(NEW.group_id, u);
        END LOOP;
    END IF;
    IF NEW.is_deleted AND NOT OLD.is_deleted AND EXISTS (
        SELECT 1 FROM debt_items d
        JOIN repayment_allocations a ON a.debt_id = d.debt_id
        JOIN repayments r ON r.repayment_id = a.repayment_id AND NOT r.is_deleted
        WHERE d.expense_id = NEW.expense_id
    ) THEN
        RAISE EXCEPTION 'expense % has repayments against it; delete those first', NEW.expense_id
              USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END $$;

CREATE TRIGGER expense_delete_guard BEFORE UPDATE OF is_deleted ON expenses
    FOR EACH ROW EXECUTE FUNCTION trg_expense_delete_guard();

-- ─────────────────────────── R9: cross-group transfers ──────────────────────

CREATE FUNCTION check_transfer(p_transfer UUID) RETURNS void
LANGUAGE plpgsql AS $$
DECLARE
    t         debt_transfers%ROWTYPE;
    rep_all   INT;  rep_live  INT;
    exp_all   INT;  exp_live  INT;
BEGIN
    SELECT * INTO t FROM debt_transfers WHERE transfer_id = p_transfer;
    IF NOT FOUND THEN
        RETURN;
    END IF;

    -- Soft delete: both sides go (or come back) together. A whole deleted
    -- transfer is fine; one live side alone would count the debt twice.
    SELECT count(*), count(*) FILTER (WHERE NOT is_deleted) INTO rep_all, rep_live
    FROM repayments WHERE transfer_id = p_transfer;
    SELECT count(*), count(*) FILTER (WHERE NOT is_deleted) INTO exp_all, exp_live
    FROM expenses WHERE transfer_id = p_transfer;
    IF rep_all > 0 AND exp_all > 0 THEN
        IF rep_live = 0 AND exp_live = 0 THEN
            RETURN;
        END IF;
        IF rep_live = 0 OR exp_live = 0 THEN
            RAISE EXCEPTION 'transfer %: delete or restore its repayment and its expense together', p_transfer
                  USING ERRCODE = 'check_violation';
        END IF;
    END IF;

    -- source side: debtor repays creditor
    IF NOT EXISTS (SELECT 1 FROM repayments
                   WHERE transfer_id = p_transfer AND group_id = t.source_group_id
                     AND payer_id = t.debtor_id AND payee_id = t.creditor_id) THEN
        RAISE EXCEPTION 'transfer %: missing or wrong repayment in source group', p_transfer
              USING ERRCODE = 'check_violation';
    END IF;

    -- target side: creditor is the only payer, debtor the only splitter
    IF NOT EXISTS (SELECT 1 FROM expenses e
                   WHERE e.transfer_id = p_transfer AND e.group_id = t.target_group_id
                     AND (SELECT array_agg(user_id) FROM expense_payers p WHERE p.expense_id = e.expense_id)
                         = ARRAY[t.creditor_id]
                     AND (SELECT array_agg(user_id) FROM expense_splits s WHERE s.expense_id = e.expense_id)
                         = ARRAY[t.debtor_id]) THEN
        RAISE EXCEPTION 'transfer %: missing or wrong expense in target group', p_transfer
              USING ERRCODE = 'check_violation';
    END IF;
END $$;

CREATE FUNCTION trg_check_transfer() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF TG_TABLE_NAME = 'debt_transfers' THEN
        PERFORM assert_member(NEW.source_group_id, NEW.debtor_id);
        PERFORM assert_member(NEW.source_group_id, NEW.creditor_id);
        PERFORM assert_member(NEW.target_group_id, NEW.debtor_id);
        PERFORM assert_member(NEW.target_group_id, NEW.creditor_id);
        PERFORM check_transfer(NEW.transfer_id);
    ELSIF NEW.transfer_id IS NOT NULL THEN
        PERFORM check_transfer(NEW.transfer_id);
    END IF;
    RETURN NULL;
END $$;

CREATE CONSTRAINT TRIGGER transfer_consistency
    AFTER INSERT ON debt_transfers
    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION trg_check_transfer();
CREATE CONSTRAINT TRIGGER transfer_repayment_consistency
    AFTER UPDATE ON repayments
    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION trg_check_transfer();
CREATE CONSTRAINT TRIGGER transfer_expense_consistency
    AFTER UPDATE ON expenses
    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION trg_check_transfer();

-- ─────────────────────────── R10: version / updated_at ──────────────────────
-- App updates with  ... WHERE id = $1 AND version = $2 ; 0 rows => 409 Conflict.

CREATE FUNCTION trg_bump_version() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    NEW.version    := OLD.version + 1;
    NEW.updated_at := now();
    RETURN NEW;
END $$;

CREATE TRIGGER expenses_version   BEFORE UPDATE ON expenses   FOR EACH ROW EXECUTE FUNCTION trg_bump_version();
CREATE TRIGGER repayments_version BEFORE UPDATE ON repayments FOR EACH ROW EXECUTE FUNCTION trg_bump_version();
CREATE TRIGGER exchanges_version  BEFORE UPDATE ON exchanges  FOR EACH ROW EXECUTE FUNCTION trg_bump_version();

-- ─────────────────────────── derived views ──────────────────────────────────

-- Debt status is computed, never stored, so it can't disagree with repayments.
CREATE VIEW v_debt_status AS
SELECT d.debt_id,
       d.expense_id,
       e.group_id,
       e.currency,
       d.creditor_id,
       d.debtor_id,
       d.amount,
       COALESCE(s.settled, 0.00)                     AS settled,
       d.amount - COALESCE(s.settled, 0.00)          AS remaining,
       CASE WHEN COALESCE(s.settled, 0) = 0       THEN 'unpaid'
            WHEN COALESCE(s.settled, 0) < d.amount THEN 'partial'
            ELSE 'settled' END                       AS status
FROM debt_items d
JOIN expenses e ON e.expense_id = d.expense_id AND NOT e.is_deleted
-- LATERAL: sums only this debt's allocations (index idx_allocations_debt_cover).
-- A GROUP BY subquery would sum every allocation in the database first.
LEFT JOIN LATERAL (
    SELECT SUM(a.applied_amount) AS settled
    FROM repayment_allocations a
    JOIN repayments r ON r.repayment_id = a.repayment_id AND NOT r.is_deleted
    WHERE a.debt_id = d.debt_id
) s ON TRUE;

-- Net balance per member per currency (decision D2, docs/decisions.md).
-- Positive = the group owes this user.
--   * records from original mode count through their debts: what is still
--     unpaid (so a cross-currency repayment that settles a debt clears it, M1);
--   * records from simplified mode (expenses without debts, repayments without
--     allocations, exchanges) count with their raw amounts.
-- An expense without debts in original mode nets to 0 per person, so it adds nothing.
CREATE VIEW v_member_balances AS
SELECT group_id, user_id, currency, SUM(delta) AS balance
FROM (
    SELECT group_id, creditor_id AS user_id, currency,  remaining AS delta FROM v_debt_status WHERE remaining > 0
    UNION ALL
    SELECT group_id, debtor_id, currency, -remaining FROM v_debt_status WHERE remaining > 0
    UNION ALL
    SELECT e.group_id, p.user_id, e.currency,  p.paid_amount
    FROM expense_payers p JOIN expenses e USING (expense_id)
    WHERE NOT e.is_deleted AND NOT EXISTS (SELECT 1 FROM debt_items d WHERE d.expense_id = e.expense_id)
    UNION ALL
    SELECT e.group_id, s.user_id, e.currency, -s.owed_amount
    FROM expense_splits s JOIN expenses e USING (expense_id)
    WHERE NOT e.is_deleted AND NOT EXISTS (SELECT 1 FROM debt_items d WHERE d.expense_id = e.expense_id)
    UNION ALL
    SELECT group_id, payer_id, currency,  amount FROM repayments r
    WHERE NOT is_deleted AND NOT EXISTS (SELECT 1 FROM repayment_allocations a WHERE a.repayment_id = r.repayment_id)
    UNION ALL
    SELECT group_id, payee_id, currency, -amount FROM repayments r
    WHERE NOT is_deleted AND NOT EXISTS (SELECT 1 FROM repayment_allocations a WHERE a.repayment_id = r.repayment_id)
    UNION ALL
    SELECT group_id, user_a_id, from_currency,  from_amount FROM exchanges WHERE NOT is_deleted
    UNION ALL
    SELECT group_id, user_a_id, to_currency,   -to_amount   FROM exchanges WHERE NOT is_deleted
    UNION ALL
    SELECT group_id, user_b_id, from_currency, -from_amount FROM exchanges WHERE NOT is_deleted
    UNION ALL
    SELECT group_id, user_b_id, to_currency,    to_amount   FROM exchanges WHERE NOT is_deleted
) x
GROUP BY group_id, user_id, currency;

-- ─────────────────────────── R11: leave only when settled ───────────────────
-- A member who left can't be on new records (R3), so they could never settle
-- up afterwards. Runs after the row is locked: a running save that involves
-- this member (R3 holds FOR SHARE on the row) finishes first and is counted.
CREATE FUNCTION trg_leave_needs_zero_balance() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    b RECORD;
BEGIN
    IF OLD.left_at IS NULL AND NEW.left_at IS NOT NULL THEN
        SELECT currency, balance INTO b FROM v_member_balances
        WHERE group_id = NEW.group_id AND user_id = NEW.user_id AND balance <> 0
        ORDER BY currency LIMIT 1;
        IF FOUND THEN
            RAISE EXCEPTION 'You still have an unsettled balance (% %) in this group. Settle up before leaving.',
                  b.currency, b.balance USING ERRCODE = 'check_violation';
        END IF;
        -- Original mode settles debt by debt: a net 0 (owing B 100, owed 100 by C)
        -- would leave C's debt to someone who can no longer be repaid (R3).
        IF group_mode(NEW.group_id) = 'original' AND EXISTS (
            SELECT 1 FROM v_debt_status
            WHERE group_id = NEW.group_id AND remaining > 0 AND NEW.user_id IN (debtor_id, creditor_id)) THEN
            RAISE EXCEPTION 'You still have unpaid debts in this group. Settle them before leaving.'
                  USING ERRCODE = 'check_violation';
        END IF;
    END IF;
    RETURN NEW;
END $$;

CREATE TRIGGER leave_needs_zero_balance BEFORE UPDATE OF left_at ON group_members
    FOR EACH ROW EXECUTE FUNCTION trg_leave_needs_zero_balance();

COMMIT;
