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

# Without the visibility map from VACUUM, index-only scans also read the table
# (e.g. right after a pg_restore), and the index gains shrink.
run_sql -c "VACUUM (ANALYZE, PARALLEL 0);"  # parallel vacuum needs more than Docker's 64 MB /dev/shm

# Both versions must return the same rows before their timings mean anything.
strip() { sed 's/;[[:space:]]*$//' "db/analysis/$1.sql"; }
# No parallel workers: four parallel hash joins in one statement overflow Docker's 64 MB /dev/shm.
diff_rows=$(run_sql -qAt -c "SET max_parallel_workers_per_gather = 0;" -c "
SELECT count(*) FROM (
    (SELECT * FROM ($(strip a2)) a EXCEPT ALL SELECT * FROM ($(strip a2_v2)) b)
    UNION ALL
    (SELECT * FROM ($(strip a2_v2)) b EXCEPT ALL SELECT * FROM ($(strip a2)) a)
) d;")
if [ "$diff_rows" != "0" ]; then
    echo "a2 and a2_v2 return different rows ($diff_rows)" >&2
    exit 1
fi
echo "a2 and a2_v2 return the same rows"

# Baseline = the indexes before Package A: a plain (debt_id) index on allocations.
run_sql -c "
DROP INDEX IF EXISTS idx_allocations_debt_cover;
DROP INDEX IF EXISTS idx_repayments_active_cover;
CREATE INDEX IF NOT EXISTS idx_allocations_debt ON repayment_allocations (debt_id);
"

run_query a2 baseline
run_query a2_v2 rewrite_only

run_sql -c "
DROP INDEX idx_allocations_debt;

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
