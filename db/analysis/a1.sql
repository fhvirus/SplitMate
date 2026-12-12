WITH category_spending AS (
    SELECT
        e.currency,
        COALESCE(c.name, 'Uncategorized') AS category,
        COUNT(*) AS expense_count,
        SUM(e.amount) AS total_spending
    FROM expenses e
    LEFT JOIN categories c
        ON e.category_id = c.category_id
    WHERE NOT e.is_deleted
    GROUP BY e.currency, c.name
),
ranked AS (
    SELECT *,
        RANK() OVER (
            PARTITION BY currency
            ORDER BY total_spending DESC
        ) AS spending_rank
    FROM category_spending
)
SELECT *
FROM ranked
WHERE spending_rank <= 3
ORDER BY currency, spending_rank, category;
