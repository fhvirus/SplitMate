WITH settled_debts AS (
    SELECT
        d.debt_id,
        e.currency,
        e.expense_date,
        MAX(r.repayment_date) AS settled_date
    FROM debt_items d
    JOIN expenses e
        ON e.expense_id = d.expense_id
    JOIN repayment_allocations a
        ON a.debt_id = d.debt_id
    JOIN repayments r
        ON r.repayment_id = a.repayment_id
    WHERE NOT e.is_deleted
        AND NOT r.is_deleted
    GROUP BY d.debt_id, d.amount,
        e.currency, e.expense_date
    HAVING SUM(a.applied_amount) = d.amount
)
SELECT
    currency,
    COUNT(*) AS settled_debt_count,
    ROUND(AVG(settled_date - expense_date), 2)
        AS avg_repayment_days,
    MIN(settled_date - expense_date)
        AS min_repayment_days,
    MAX(settled_date - expense_date)
        AS max_repayment_days
FROM settled_debts
GROUP BY currency
ORDER BY avg_repayment_days DESC;
