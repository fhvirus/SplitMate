SELECT
    DATE_TRUNC('month', e.expense_date)::DATE AS month,
    COUNT(*) AS total_expenses,
    COUNT(*) FILTER (
        WHERE e.currency <> g.base_currency
    ) AS cross_currency_expenses,
    ROUND(
        100.0 * COUNT(*) FILTER (
            WHERE e.currency <> g.base_currency
        ) / COUNT(*),
        2
    ) AS cross_currency_percentage,
    COUNT(DISTINCT e.currency) AS currencies_used
FROM expenses e
JOIN groups g
    ON g.group_id = e.group_id
WHERE NOT e.is_deleted
GROUP BY DATE_TRUNC('month', e.expense_date)
ORDER BY month;
