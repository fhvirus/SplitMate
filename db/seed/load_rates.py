"""Load historical ECB exchange rates into PostgreSQL."""

import csv
import os
from pathlib import Path
from datetime import date
from decimal import Decimal

import psycopg


CSV_PATH = Path(__file__).parent / "out" / "eurofxref-hist.csv"


def main():
    database_url = os.environ["DATABASE_URL"]

    with psycopg.connect(database_url) as conn:
        with conn.cursor() as cur:

            cur.execute("SELECT code FROM currencies")
            currencies = {row[0].strip() for row in cur.fetchall()}

            records = []

            with CSV_PATH.open(encoding="utf-8-sig", newline="") as file:
                reader = csv.DictReader(file)

                for row in reader:
                    rate_date = date.fromisoformat(row["Date"].strip())

                    for code in sorted(currencies - {"EUR"}):
                        value = row.get(code, "").strip()

                        if value in ("", "N/A"):
                            continue

                        rate = Decimal(value)

                        if rate > 0:
                            records.append(
                                ("EUR", code, rate_date, rate, "ECB")
                            )

            if not records:
                raise ValueError("No valid ECB rates found")

            cur.executemany(
                """
                INSERT INTO exchange_rates
                    (base_code, quote_code, rate_date, rate, source)
                VALUES (%s, %s, %s, %s, %s)
                ON CONFLICT (base_code, quote_code, rate_date)
                DO UPDATE SET
                    rate = EXCLUDED.rate,
                    source = EXCLUDED.source,
                    fetched_at = now()
                """,
                records,
            )

            print(f"Processed {len(records):,} ECB exchange rates.")

            cur.execute("""
                SELECT quote_code, COUNT(*)
                FROM exchange_rates
                WHERE source = 'ECB' AND base_code = 'EUR'
                GROUP BY quote_code
                ORDER BY quote_code
            """)

            for code, count in cur.fetchall():
                print(f"EUR -> {code}: {count:,} records")

    print("ECB exchange rates loaded successfully!")


if __name__ == "__main__":
    main()
