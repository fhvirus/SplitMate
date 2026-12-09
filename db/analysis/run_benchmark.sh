#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/../.."

mkdir -p db/analysis/benchmark

run_sql() {
    docker compose exec -T postgres psql \
        -U splitmate \
        -d splitmate_bench \
        -v ON_ERROR_STOP=1 \
        -P pager=off "$@"
}

run_query() {
    local query="$1"
    local label="$2"

    for i in 1 2 3; do
        echo "Testing $label - Run $i"

        {
            echo "EXPLAIN (ANALYZE, BUFFERS)"
            cat "db/analysis/$query.sql"
        } | run_sql -f - \
            > "db/analysis/benchmark/${label}_${i}.txt"

        grep "Execution Time" \
            "db/analysis/benchmark/${label}_${i}.txt"
    done
}

run_sql -c "
DROP INDEX IF EXISTS idx_allocations_debt_cover;
DROP INDEX IF EXISTS idx_repayments_active_cover;
"

run_query a2 baseline
run_query a2_v2 rewrite_only

run_sql -c "
CREATE INDEX idx_allocations_debt_cover
ON repayment_allocations (debt_id)
INCLUDE (repayment_id, applied_amount);

CREATE INDEX idx_repayments_active_cover
ON repayments (repayment_id)
WHERE NOT is_deleted;
"

run_query a2 index_only
run_query a2_v2 index_and_rewrite

echo "Benchmark completed."
