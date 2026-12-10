"""Generate synthetic MongoDB activity logs."""

import argparse
import os
import random
from datetime import datetime, timedelta, timezone

import psycopg
from pymongo import MongoClient


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--logs", type=int, default=100000)
    parser.add_argument("--batch-size", type=int, default=5000)
    args = parser.parse_args()

    if min(args.logs, args.batch_size) < 1:
        parser.error("Invalid data size")

    rng = random.Random(42)

    with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT current_database()")

            if cur.fetchone()[0] != "splitmate_bench":
                raise RuntimeError("Benchmark database required")

            cur.execute("""
                SELECT group_id, user_id
                FROM group_members
                WHERE left_at IS NULL
                ORDER BY group_id, user_id
            """)
            memberships = cur.fetchall()

            cur.execute("""
                SELECT e.expense_id, e.group_id, e.created_by
                FROM expenses e
                WHERE NOT e.is_deleted
                ORDER BY e.expense_id
                LIMIT 50000
            """)
            expenses = cur.fetchall()

    if not memberships or not expenses:
        raise RuntimeError("Generate PostgreSQL data first")

    client = MongoClient(os.environ["MONGO_URL"])
    db = client["splitmate_bench"]
    collection = db["activity_logs"]

    now = datetime.now(timezone.utc)
    generated = 0

    while generated < args.logs:
        batch = min(args.batch_size, args.logs - generated)
        documents = []

        for _ in range(batch):
            gid, uid = rng.choice(memberships)

            event = rng.choices(
                [
                    "groups",
                    "group_detail",
                    "expenses",
                    "expense_detail",
                    "create_expense",
                    "repayments",
                ],
                weights=[20, 20, 25, 15, 10, 10],
            )[0]

            method = "GET"
            query = {}

            if event == "groups":
                route = "/api/groups"
                path = route

            elif event == "group_detail":
                route = "/api/groups/{group_id}"
                path = f"/api/groups/{gid}"

            elif event == "expenses":
                route = "/api/groups/{group_id}/expenses"
                path = f"/api/groups/{gid}/expenses"
                query = {
                    "limit": "50",
                    "offset": str(rng.choice([0, 50, 100])),
                }

            elif event == "expense_detail":
                eid, gid, uid = rng.choice(expenses)
                route = "/api/expenses/{expense_id}"
                path = f"/api/expenses/{eid}"

            elif event == "create_expense":
                method = "POST"
                route = "/api/groups/{group_id}/expenses"
                path = f"/api/groups/{gid}/expenses"

            else:
                route = "/api/groups/{group_id}/repayments"
                path = f"/api/groups/{gid}/repayments"
                query = {"limit": "50", "offset": "0"}

            status = 201 if method == "POST" else 200

            if rng.random() < 0.03:
                status = rng.choice([401, 404, 422])

            if status == 401:
                uid = None

            duration = rng.lognormvariate(3.2, 0.7)

            if method == "POST":
                duration *= 1.8

            # TODO: hours are uniform, so A5 "at what hours" shows a flat line.
            # Pick the hour with weights (e.g. evening peak), then random min/sec.
            at = now - timedelta(
                seconds=rng.randint(0, 180 * 86400)
            )

            documents.append({
                "user_id": uid,
                "method": method,
                "path": path,
                "route": route,
                "query": query,
                "status": status,
                "duration_ms": round(duration, 1),
                "at": at,
            })

        collection.insert_many(documents, ordered=False)

        generated += batch

        print(
            f"Activity logs: {generated:,} / {args.logs:,}",
            flush=True,
        )

    print("Total documents:", collection.count_documents({}))
    client.close()


if __name__ == "__main__":
    main()
