WITH settled AS (
    SELECT
        a.debt_id,
        SUM(a.applied_amount) AS settled_amount
    FROM repayment_allocations a
    JOIN repayments r
        ON r.repayment_id = a.repayment_id
    WHERE NOT r.is_deleted
    GROUP BY a.debt_id
),
outstanding AS (
    SELECT
        e.group_id,
        e.currency,
        e.expense_date,
        d.debtor_id,
        d.amount - COALESCE(s.settled_amount, 0)
            AS remaining
    FROM debt_items d
    JOIN expenses e
        ON e.expense_id = d.expense_id
    LEFT JOIN settled s
        ON s.debt_id = d.debt_id
    WHERE NOT e.is_deleted
        AND e.expense_date < CURRENT_DATE - 90
)
SELECT
    g.group_id,
    g.group_name,
    o.currency,
    COUNT(*) AS outstanding_debts,
    COUNT(DISTINCT o.debtor_id) AS debtor_count,
    SUM(o.remaining) AS total_outstanding,
    MAX(CURRENT_DATE - o.expense_date)
        AS oldest_debt_days
FROM outstanding o
JOIN groups g
    ON g.group_id = o.group_id
WHERE o.remaining > 0
GROUP BY g.group_id, g.group_name, o.currency
ORDER BY outstanding_debts DESC, oldest_debt_days DESC,
    g.group_id, o.currency
LIMIT 50;
