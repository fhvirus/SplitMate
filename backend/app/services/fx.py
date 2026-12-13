"""Exchange-rate lookup from the exchange_rates table (market reference data)."""

from datetime import date
from decimal import Decimal

from psycopg import Connection


def latest_rate(conn: Connection, base: str, quote: str, on: date | None = None) -> dict | None:
    """Most recent rate on or before `on` for 1 base = ? quote.

    Two candidates, the newer one wins:
      * the stored pair directly or its inverse (e.g. an operator's manual rate);
      * a cross rate via EUR, since ECB publishes EUR-based rates only:
        1 base = (EUR->quote) / (EUR->base) quote, from the latest day that has both.
    Same day: the direct pair, so an operator's correction beats the ECB rate.
    Returns {"rate": Decimal, "rate_date": date} or None if no data.
    """
    if base == quote:
        return {"rate": Decimal(1), "rate_date": on}
    direct = conn.execute(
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
    # EUR itself has no EUR->EUR row, so it counts as rate 1 on any day that has the other side.
    cross = conn.execute(
        """
        SELECT x.rate_date, x.to_quote / x.to_base AS rate
        FROM (
            SELECT rate_date,
                   CASE WHEN %(b)s = 'EUR' THEN 1 ELSE max(rate) FILTER (WHERE quote_code = %(b)s) END AS to_base,
                   CASE WHEN %(q)s = 'EUR' THEN 1 ELSE max(rate) FILTER (WHERE quote_code = %(q)s) END AS to_quote
            FROM exchange_rates
            WHERE base_code = 'EUR' AND quote_code IN (%(b)s, %(q)s)
              AND rate_date <= COALESCE(%(on)s, CURRENT_DATE)
            GROUP BY rate_date
        ) x
        WHERE x.to_base IS NOT NULL AND x.to_quote IS NOT NULL
        ORDER BY x.rate_date DESC
        LIMIT 1
        """,
        {"b": base, "q": quote, "on": on},
    ).fetchone()
    if direct and cross:
        return direct if direct["rate_date"] >= cross["rate_date"] else cross
    return direct or cross
