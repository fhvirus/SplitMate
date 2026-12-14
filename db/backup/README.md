# Database Backups

The backup is the 1M-expense benchmark data set (`splitmate_bench`), for course requirement R8.

- `splitmate.dump.part-*`: PostgreSQL custom-format `pg_dump`, split into 90 MB parts (GitHub refuses files over
  100 MB). Restore with `pg_restore`.
- `mongo.archive.gz`: compressed `mongodump` archive with the 100,000 synthetic `activity_logs`.

The files are stored in plain git (not Git LFS), so any clone has them without extra tools.

## Schema version

The Postgres dump is the first backup (commit `801b356`), committed again for the final submission instead of a
rebuild: the same files are already in git history, so the clone doesn't grow by another ~230 MB. It was made before
the last schema changes, so after restoring, `splitmate_bench` still has the old `idx_allocations_debt` index and
allows currencies with 4 decimals. The data is the same 1M-expense data set used in the report: all 15 row counts
(report Table 17) and the results of A1–A4 match.

`mongo.archive.gz` was dumped again on 2026-12-15 from the MongoDB data the report used (after the daily pattern was
added to `generate_mongo.py`), so A5 gives exactly report Tables 18 and 19. The copy in `801b356` has a flat
~4,100 requests every hour.

## Restoring

Into new `splitmate_bench` databases (Postgres and MongoDB), so dev data is untouched (~1 min).

```bash
docker compose exec postgres createdb -U splitmate splitmate_bench
cat db/backup/splitmate.dump.part-* | docker compose exec -T postgres pg_restore -U splitmate -d splitmate_bench --no-owner
docker compose exec postgres psql -U splitmate -d splitmate_bench -c 'VACUUM ANALYZE'   # ~1 min; without it A2 takes 10+ min
docker compose exec -T mongo mongorestore --drop --archive --gzip < db/backup/mongo.archive.gz
```

Then look at the data with `docker compose exec postgres psql -U splitmate -d splitmate_bench`. The app keeps using
the small `splitmate` database. To restore again, first run `docker compose exec postgres dropdb -U splitmate splitmate_bench`.

## Making the final backup

A full `pg_dump` also holds the schema of the day it was made. The copy in `801b356` predates later schema changes
(e.g. it still has `idx_allocations_debt`), so restoring it gives a database that doesn't match `db/*.sql`.
Rebuild the backup **after the last schema change**, from the repo root, with the old files in `$OLD` (~6 min):

```bash
# 1. Empty database from the current schema, rules and indexes (reference data comes from the dump)
docker compose exec postgres dropdb -U splitmate --if-exists splitmate_bench
docker compose exec postgres createdb -U splitmate splitmate_bench
for f in 01_schema 02_constraints 03_indexes; do
  docker compose exec -T postgres psql -U splitmate -d splitmate_bench -v ON_ERROR_STOP=1 -q -f /docker-entrypoint-initdb.d/$f.sql
done

# 2. Only the data from the old dump (~1 min). Triggers are off while loading, so step 3 checks the rules.
cat $OLD/splitmate.dump.part-* | docker compose exec -T postgres pg_restore -U splitmate -d splitmate_bench \
  --data-only --disable-triggers --no-owner

# 3. Check the rules with the same functions the triggers call (~2.5 min). Stops at the first bad row.
docker compose exec -T postgres psql -U splitmate -d splitmate_bench -v ON_ERROR_STOP=1 <<'SQL'
SELECT count(*) AS expenses_ok    FROM (SELECT check_expense(expense_id)     FROM expenses)   x;  -- R1, R2
SELECT count(*) AS repayments_ok  FROM (SELECT check_repayment(repayment_id) FROM repayments) x;  -- R7
SELECT count(*) AS overpaid_debts FROM v_debt_status WHERE remaining < 0;                         -- R6: must be 0
VACUUM ANALYZE;
SQL

# 4. The new backup (Mongo: restore $OLD/mongo.archive.gz first if splitmate_bench isn't in Mongo yet)
rm -f db/backup/splitmate.dump.part-*
docker compose exec -T postgres pg_dump -U splitmate -Fc splitmate_bench | split -b 90m - db/backup/splitmate.dump.part-
docker compose exec -T mongo mongodump --db splitmate_bench --archive --gzip > db/backup/mongo.archive.gz
```

Step 2 works while the tables keep their columns. If a column was added, removed or renamed, generate the data again
instead ([docs/data-generation.md](../../docs/data-generation.md#reproduce), ~30 min).

Then test [Restoring](#restoring) from a fresh clone, and commit the files.
