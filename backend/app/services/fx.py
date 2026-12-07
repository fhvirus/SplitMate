"""Exchange-rate lookup from the exchange_rates table (market reference data)."""

from datetime import date
from decimal import Decimal

from psycopg import Connection


def latest_rate(conn: Connection, base: str, quote: str, on: date | None = None) -> dict | None:
    """Most recent rate on or before `on` for 1 base = ? quote.

    Uses the stored pair directly or its inverse. Returns
    {"rate": Decimal, "rate_date": date} or None if no data.
    TODO: cross rates via EUR (ECB publishes EUR-based rates only).
    """
    if base == quote:
        return {"rate": Decimal(1), "rate_date": on}
    row = conn.execute(
        """
        SELECT rate_date,
               CASE WHEN base_code = %(b)s THEN rate ELSE 1 / rate END AS rate
        FROM exchange_rates
        WHERE ((base_code = %(b)s AND quote_code = %(q)s) OR (base_code = %(q)s AND quote_code = %(b)s))
          AND rate_date <= COALESCE(%(on)s, CURRENT_DATE)
        ORDER BY rate_date DESC
        LIMIT 1
        """,
        {"b": base, "q": quote, "on": on},
    ).fetchone()
    return row
