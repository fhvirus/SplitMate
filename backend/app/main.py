"""SplitMate API.

Run from backend/:   uvicorn app.main:app --reload
Interactive docs:    http://localhost:8000/docs
"""

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from psycopg import errors as pg

from .config import settings
from .db import mongo, pool
from .logging_mw import ActivityLogMiddleware
from .seed import seed_demo_data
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

app.add_middleware(ActivityLogMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

for r in (auth, reference, groups, expenses, repayments, exchanges, transfers, balances, admin):
    app.include_router(r.router, prefix="/api")


# ── database rule violations -> readable HTTP errors ──
# Triggers in db/constraints.sql raise check_violation with a message that
# says which rule broke; pass it to the client instead of a 500.
@app.exception_handler(pg.CheckViolation)
async def check_violation(_: Request, exc: pg.CheckViolation):
    return JSONResponse(status_code=422, content={"detail": exc.diag.message_primary})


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
