"""Database connections.

PostgreSQL: one connection pool for the app. Each request that depends on
`get_conn` gets its own connection and runs in ONE transaction:
  - the request finishes normally  -> COMMIT
  - any exception is raised        -> ROLLBACK
Deferred consistency triggers (db/constraints.sql) fire at that COMMIT.

MongoDB: a single client for behavior logs (activity_logs).
"""

from collections.abc import Iterator

from psycopg import Connection
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool
from pymongo import MongoClient

from .config import settings

pool = ConnectionPool(
    settings.database_url,
    min_size=1,
    max_size=10,
    kwargs={"row_factory": dict_row},
    # Test each connection before handing it out (one round trip): after a
    # Postgres restart the pooled ones are dead, and the next request got a 500.
    check=ConnectionPool.check_connection,
    open=False,
)

# timeoutMS caps every operation, not just connecting: a stalled Mongo must not
# hang API requests (each one waits for its log insert).
mongo = MongoClient(settings.mongo_url, timeoutMS=500)
mongo_db = mongo[settings.mongo_db]


def get_conn() -> Iterator[Connection]:
    """FastAPI dependency: a pooled connection wrapped in one transaction."""
    with pool.connection() as conn:  # commits on success, rolls back on exception
        yield conn
