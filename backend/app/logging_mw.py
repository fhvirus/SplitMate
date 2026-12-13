"""Behavior logging to MongoDB (the NoSQL part of the project).

Every API request becomes one document in `activity_logs`:
    {user_id, method, path, route, status, duration_ms, at}

If MongoDB is down, logging is skipped for 30 s instead of slowing every request.
Analysed by A5 (db/analysis/a5.js, docs/sql-features.md). Optional later: richer
events (search terms, which group/expense was opened).
"""

import logging
import time
from datetime import UTC, datetime

from starlette.concurrency import run_in_threadpool
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request

from .auth import decode_token
from .config import settings
from .db import mongo_db

log = logging.getLogger("splitmate.activity")
_paused_until = 0.0


def _insert(doc: dict) -> None:
    global _paused_until
    try:
        mongo_db.activity_logs.insert_one(doc)
    except Exception as exc:  # noqa: BLE001 - logging must never break a request
        _paused_until = time.monotonic() + 30
        log.warning("activity log skipped for 30s: %s", exc)


class ActivityLogMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        start = time.perf_counter()
        response = await call_next(request)

        if (
            settings.activity_log_enabled
            and request.url.path.startswith("/api/")
            and time.monotonic() >= _paused_until
        ):
            auth = request.headers.get("authorization", "")
            payload = decode_token(auth[7:]) if auth.lower().startswith("bearer ") else None
            route = request.scope.get("route")
            doc = {
                "user_id": int(payload["sub"]) if payload else None,
                "method": request.method,
                "path": request.url.path,
                "route": getattr(route, "path", None),  # e.g. /api/groups/{group_id}
                "query": dict(request.query_params),
                "status": response.status_code,
                "duration_ms": round((time.perf_counter() - start) * 1000, 1),
                "at": datetime.now(UTC),
            }
            await run_in_threadpool(_insert, doc)
        return response
