SELECT
    g.group_id,
    g.group_name,
    v.currency,
    COUNT(*) AS outstanding_debts,
    COUNT(DISTINCT v.debtor_id) AS debtor_count,
    SUM(v.remaining) AS total_outstanding,
    MAX(CURRENT_DATE - e.expense_date) AS oldest_debt_days
FROM v_debt_status v
JOIN expenses e
    ON e.expense_id = v.expense_id
JOIN groups g
    ON g.group_id = v.group_id
WHERE v.remaining > 0
    AND e.expense_date < CURRENT_DATE - 90
GROUP BY g.group_id, g.group_name, v.currency
ORDER BY outstanding_debts DESC, oldest_debt_days DESC,
    g.group_id, v.currency
LIMIT 50;
