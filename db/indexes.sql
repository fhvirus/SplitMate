-- SplitMate indexes. Run after constraints.sql.
--
-- PostgreSQL does NOT index foreign-key columns automatically. The indexes
-- below cover the FK lookups every page needs; they are the baseline.
-- Query-specific indexes are at the end, measured in docs/performance.md.

CREATE INDEX idx_group_members_user      ON group_members (user_id);
CREATE INDEX idx_expenses_group_date     ON expenses (group_id, expense_date DESC);
CREATE INDEX idx_expense_payers_user     ON expense_payers (user_id);
CREATE INDEX idx_expense_splits_user     ON expense_splits (user_id);
CREATE INDEX idx_debt_items_expense      ON debt_items (expense_id);
CREATE INDEX idx_repayments_group_date   ON repayments (group_id, repayment_date DESC);
CREATE INDEX idx_exchanges_group_date    ON exchanges (group_id, exchange_date DESC);
CREATE INDEX idx_audit_logs_group_time   ON audit_logs (group_id, acted_at DESC);

-- Package A: debt analysis optimization (docs/performance.md).
-- The covering index replaces a plain (debt_id) index: same leading key, so
-- the planner never used the plain one, but every insert still updated it.

CREATE INDEX idx_allocations_debt_cover
ON repayment_allocations (debt_id)
INCLUDE (repayment_id, applied_amount);

CREATE INDEX idx_repayments_active_cover
ON repayments (repayment_id)
WHERE NOT is_deleted;
