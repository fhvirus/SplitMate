# Database Backups

The PostgreSQL backup is split into multiple files
to comply with GitHub's file size limit.

Reassemble before restoring:

```bash
cat db/backup/splitmate.dump.part-* > /tmp/splitmate.dump
```

The PostgreSQL backup uses the custom pg_dump format
and can be restored with pg_restore.

The MongoDB backup uses the compressed mongodump
archive format and contains 100,000 activity logs.

Both backups were generated from splitmate_bench.
