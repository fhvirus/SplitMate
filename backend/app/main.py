"""SplitMate API.

Run from backend/:   uvicorn app.main:app --reload
Interactive docs:    http://localhost:8000/docs
"""

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from psycopg import errors as pg

from .config import settings
from .db import mongo, pool
from .logging_mw import ActivityLogMiddleware
from .seed import seed_demo_data
from .services.settlement import SplitError
from .routers import admin, auth, balances, exchanges, expenses, groups, reference, repayments, transfers


@asynccontextmanager
async def lifespan(_: FastAPI):
    pool.open()
    if settings.seed_demo:
        seed_demo_data()
    yield
    pool.close()
    mongo.close()


app = FastAPI(title="SplitMate API", version="0.1.0", lifespan=lifespan)

# No CORS middleware: the browser calls the API through the Vite proxy
# (frontend/vite.config.js), so page and API share one origin.
app.add_middleware(ActivityLogMiddleware)

for r in (auth, reference, groups, expenses, repayments, exchanges, transfers, balances, admin):
    app.include_router(r.router, prefix="/api")


# ── database rule violations -> readable HTTP errors ──
# Triggers in db/constraints.sql raise check_violation with a message that
# says which rule broke; pass it to the client instead of a 500.
@app.exception_handler(pg.CheckViolation)
async def check_violation(_: Request, exc: pg.CheckViolation):
    return JSONResponse(status_code=422, content={"detail": exc.diag.message_primary})


# Input that can't be split (services/settlement.py): explain why, as a 422.
@app.exception_handler(SplitError)
async def split_error(_: Request, exc: SplitError):
    return JSONResponse(status_code=422, content={"detail": str(exc)})


# Two transactions waited on each other's locks; Postgres cancelled one.
# Nothing was saved, and trying again works.
@app.exception_handler(pg.DeadlockDetected)
async def deadlock(_: Request, exc: pg.DeadlockDetected):
    return JSONResponse(status_code=409, content={"detail": "Someone else was changing the same records. Try again."})


@app.exception_handler(pg.UniqueViolation)
async def unique_violation(_: Request, exc: pg.UniqueViolation):
    return JSONResponse(status_code=409, content={"detail": "Already exists: " + (exc.diag.constraint_name or "")})


@app.exception_handler(pg.ForeignKeyViolation)
async def fk_violation(_: Request, exc: pg.ForeignKeyViolation):
    return JSONResponse(status_code=422, content={"detail": "Referenced row not found: " + (exc.diag.constraint_name or "")})


@app.get("/api/health", tags=["health"])
def health():
    status = {"postgres": "down", "mongo": "down"}
    try:
        with pool.connection() as conn:
            conn.execute("SELECT 1")
        status["postgres"] = "ok"
    except Exception:  # noqa: BLE001
        pass
    try:
        mongo.admin.command("ping")
        status["mongo"] = "ok"
    except Exception:  # noqa: BLE001
        pass
    return status
