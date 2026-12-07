"""Reference data for forms: currencies and categories (read-only for users)."""

from fastapi import APIRouter

from ..auth import Conn
from ..schemas import CategoryOut, CurrencyOut

router = APIRouter(tags=["reference"])


@router.get("/currencies", response_model=list[CurrencyOut])
def list_currencies(conn: Conn):
    return conn.execute("SELECT * FROM currencies WHERE is_active ORDER BY code").fetchall()


@router.get("/categories", response_model=list[CategoryOut])
def list_categories(conn: Conn):
    return conn.execute("SELECT * FROM categories WHERE is_active ORDER BY category_id").fetchall()
