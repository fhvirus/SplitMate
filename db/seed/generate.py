"""Generate synthetic SplitMate data for performance testing."""

import argparse
import os
import random
import sys
import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import psycopg
from psycopg.types.json import Jsonb

sys.path.insert(0, "/app")

from app.services.settlement import compute_splits, generate_debts


def copy_rows(cur, table, columns, rows):
    sql = f"COPY {table} ({', '.join(columns)}) FROM STDIN"

    with cur.copy(sql) as copy:
        for row in rows:
            copy.write_row(row)


def reserve_ids(cur, table, column, count):
    cur.execute(
        """
        SELECT nextval(pg_get_serial_sequence(%s, %s))
        FROM generate_series(1, %s)
        """,
        (table, column, count),
    )
    return [row[0] for row in cur.fetchall()]



def generate_extra_records(cur, rng, expenses, debt_rows, group_info, currencies):
    expense_map = {e[0]: e for e in expenses}
    group_map = {g[0]: g for g in group_info}

    repayments = []
    allocations = []
    exchanges = []
    audits = []

    today = date.today()

    for e in expenses:
        eid, gid, title, day, currency, amount = e[:6]

        audits.append((
            gid, e[8], "expense", str(eid), "create",
            Jsonb({
                "title": title,
                "amount": str(amount),
                "currency": currency,
                "expense_date": str(day),
            }),
            e[9],
        ))

    # Select debts belonging to this batch.
    ids = list(expense_map)

    cur.execute("""
        SELECT debt_id, expense_id, creditor_id,
               debtor_id, amount
        FROM debt_items
        WHERE expense_id = ANY(%s)
        ORDER BY debt_id
    """, (ids,))

    selected = []

    for debt in cur.fetchall():
        if rng.random() < 0.35:
            selected.append(debt)

    repayment_ids = reserve_ids(
        cur, "repayments", "repayment_id", len(selected)
    )

    for rid, debt in zip(repayment_ids, selected):
        did, eid, creditor, debtor, amount = debt
        e = expense_map[eid]

        gid, day, currency = e[1], e[3], e[4]
        unit = Decimal(1).scaleb(-currencies[currency])

        paid = amount

        if rng.random() < 0.3:
            paid = (amount / 2).quantize(unit)
            if paid <= 0:
                paid = amount

        repayment_date = min(
            today, day + timedelta(days=rng.randint(1, 60))
        )

        timestamp = datetime.combine(
            repayment_date, datetime.min.time(), timezone.utc
        )

        repayments.append((
            rid, gid, debtor, creditor, currency, paid,
            repayment_date, debtor, timestamp, timestamp,
        ))

        allocations.append((rid, did, paid, paid))

        audits.append((
            gid, debtor, "repayment", str(rid), "create",
            Jsonb({
                "payer_id": debtor,
                "payee_id": creditor,
                "currency": currency,
                "amount": str(paid),
                "repayment_date": str(repayment_date),
                "allocations": [{
                    "debt_id": did,
                    "paid_amount": str(paid),
                    "applied_amount": str(paid),
                }],
            }),
            timestamp,
        ))


    # Repayments in simplified groups have no allocations.
    simplified_candidates = []

    for e in expenses:
        gid = e[1]
        if group_map[gid][3] != "simplified":
            continue

        if rng.random() >= 0.3:
            continue

        eid, day, currency = e[0], e[3], e[4]

        cur.execute("""
            SELECT user_id, paid_amount
            FROM expense_payers
            WHERE expense_id = %s
        """, (eid,))

        payers = [
            {"user_id": uid, "paid_amount": amount}
            for uid, amount in cur.fetchall()
        ]

        cur.execute("""
            SELECT user_id, owed_amount
            FROM expense_splits
            WHERE expense_id = %s
        """, (eid,))

        splits = [
            {"user_id": uid, "owed_amount": amount}
            for uid, amount in cur.fetchall()
        ]

        debts = generate_debts(payers, splits)

        if debts:
            debt = rng.choice(debts)
            simplified_candidates.append((
                gid, day, currency, debt
            ))

    simplified_ids = reserve_ids(
        cur, "repayments", "repayment_id",
        len(simplified_candidates)
    )

    for rid, candidate in zip(
        simplified_ids, simplified_candidates
    ):
        gid, day, currency, debt = candidate

        debtor = debt["debtor_id"]
        creditor = debt["creditor_id"]
        amount = debt["amount"]

        repayment_date = min(
            today, day + timedelta(days=rng.randint(1, 60))
        )

        timestamp = datetime.combine(
            repayment_date, datetime.min.time(), timezone.utc
        )

        repayments.append((
            rid, gid, debtor, creditor, currency, amount,
            repayment_date, debtor, timestamp, timestamp,
        ))

        audits.append((
            gid, debtor, "repayment", str(rid), "create",
            Jsonb({
                "payer_id": debtor,
                "payee_id": creditor,
                "currency": currency,
                "amount": str(amount),
                "repayment_date": str(repayment_date),
                "allocations": [],
            }),
            timestamp,
        ))

    copy_rows(
        cur, "repayments",
        [
            "repayment_id", "group_id", "payer_id",
            "payee_id", "currency", "amount",
            "repayment_date", "created_by",
            "created_at", "updated_at",
        ],
        repayments,
    )

    copy_rows(
        cur, "repayment_allocations",
        [
            "repayment_id", "debt_id",
            "paid_amount", "applied_amount",
        ],
        allocations,
    )

    # Exchanges are allowed only in simplified groups.
    candidates = [
        e for e in expenses
        if group_map[e[1]][3] == "simplified"
        and rng.random() < 0.08
    ]

    exchange_ids = reserve_ids(
        cur, "exchanges", "exchange_id", len(candidates)
    )

    for xid, e in zip(exchange_ids, candidates):
        gid, day = e[1], e[3]
        people = group_map[gid][1]
        user_a, user_b = rng.sample(people, 2)

        # Synthetic manual EUR/USD exchange.
        from_currency = "EUR"
        to_currency = "USD"
        from_amount = Decimal(rng.randint(20, 300))
        rate = Decimal(rng.randint(100, 120)) / 100
        to_amount = (from_amount * rate).quantize(
            Decimal("0.01")
        )

        timestamp = e[9]

        exchanges.append((
            xid, gid, user_a, user_b,
            from_currency, from_amount,
            to_currency, to_amount,
            "manual", day, user_a,
            timestamp, timestamp,
        ))

        audits.append((
            gid, user_a, "exchange", str(xid), "create",
            Jsonb({
                "from_currency": from_currency,
                "from_amount": str(from_amount),
                "to_currency": to_currency,
                "to_amount": str(to_amount),
                "rate_source": "manual",
            }),
            timestamp,
        ))

    copy_rows(
        cur, "exchanges",
        [
            "exchange_id", "group_id",
            "user_a_id", "user_b_id",
            "from_currency", "from_amount",
            "to_currency", "to_amount",
            "rate_source", "exchange_date",
            "created_by", "created_at", "updated_at",
        ],
        exchanges,
    )

    copy_rows(
        cur, "audit_logs",
        [
            "group_id", "actor_id", "entity_type",
            "entity_id", "action", "summary", "acted_at",
        ],
        audits,
    )

    print(
        f"Repayments: {len(repayments):,}, "
        f"Exchanges: {len(exchanges):,}, "
        f"Audit logs: {len(audits):,}"
    )



def random_parts(amount, count, minor_unit, rng):
    unit = Decimal(1).scaleb(-minor_unit)
    total = int(amount / unit)

    cuts = sorted(rng.sample(range(1, total), count - 1))
    points = [0] + cuts + [total]

    return [
        Decimal(b - a) * unit
        for a, b in zip(points, points[1:])
    ]



FAST_TRIGGERS = [
    ("expenses", "expense_consistency"),
    ("expense_payers", "expense_payers_consistency"),
    ("expense_splits", "expense_splits_consistency"),
    ("debt_items", "debt_items_consistency"),
    ("repayments", "repayment_consistency"),
    ("repayment_allocations", "allocation_consistency"),
]


def set_fast_triggers(cur, enabled):
    action = "ENABLE" if enabled else "DISABLE"

    for table, trigger in FAST_TRIGGERS:
        cur.execute(
            f"ALTER TABLE {table} {action} TRIGGER {trigger}"
        )


def validate_batch(cur, expense_ids):
    cur.execute("""
        SELECT check_expense(expense_id)
        FROM expenses
        WHERE expense_id = ANY(%s)
    """, (expense_ids,))
    cur.fetchall()

    cur.execute("""
        SELECT check_repayment(repayment_id)
        FROM repayments
        WHERE repayment_id IN (
            SELECT a.repayment_id
            FROM repayment_allocations a
            JOIN debt_items d ON d.debt_id = a.debt_id
            WHERE d.expense_id = ANY(%s)
        )
    """, (expense_ids,))
    cur.fetchall()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--users", type=int, default=100)
    parser.add_argument("--groups", type=int, default=20)
    parser.add_argument("--expenses", type=int, default=100)
    parser.add_argument("--batch-size", type=int, default=1000)
    parser.add_argument("--fast", action="store_true")
    args = parser.parse_args()

    if args.users < 6 or min(
        args.groups, args.expenses, args.batch_size
    ) < 1:
        parser.error("Invalid data size")

    rng = random.Random(42)
    run_id = uuid.uuid4().hex[:10]

    start_date = date.today() - timedelta(days=730)
    start_time = datetime.combine(
        start_date, datetime.min.time(), timezone.utc
    )

    with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
        with conn.cursor() as cur:
            if args.fast:
                cur.execute("SELECT current_database()")
                if cur.fetchone()[0] != "splitmate_bench":
                    raise RuntimeError(
                        "Fast mode requires splitmate_bench"
                    )
                print("Fast mode enabled")

            cur.execute("""
                SELECT code, minor_unit
                FROM currencies
                WHERE is_active
                  AND minor_unit <= 2
                ORDER BY code
            """)
            currencies = {
                code.strip(): unit
                for code, unit in cur.fetchall()
            }

            cur.execute("""
                SELECT category_id, name
                FROM categories
                WHERE is_active
                ORDER BY category_id
            """)
            categories = cur.fetchall()

            if not currencies or not categories:
                raise ValueError("Reference data is missing")

            # Users
            user_ids = reserve_ids(
                cur, "users", "user_id", args.users
            )

            users = [
                (
                    uid,
                    f"Seed User {i}",
                    f"seed-{run_id}-{i}@example.invalid",
                    "!",
                    start_time,
                )
                for i, uid in enumerate(user_ids)
            ]

            copy_rows(
                cur,
                "users",
                [
                    "user_id", "user_name", "email",
                    "password_hash", "created_at",
                ],
                users,
            )

            print(f"Generated {len(users):,} users")

            # Groups and memberships
            groups = []
            members = []
            group_info = []

            group_types = [
                "Tokyo Trip",
                "Taipei Flatmates",
                "Weekend Friends",
                "Seoul Vacation",
                "University Friends",
                "Family Expenses",
            ]

            for i in range(args.groups):
                gid = uuid.uuid4()
                people = rng.sample(
                    user_ids, rng.randint(2, 6)
                )
                currency = rng.choice(list(currencies))
                mode = rng.choices(
                    ["original", "simplified"],
                    weights=[70, 30],
                )[0]

                name = f"{rng.choice(group_types)} {i}"

                groups.append(
                    (
                        gid, name, currency, mode,
                        people[0], start_time,
                    )
                )

                for uid in people:
                    members.append((gid, uid, start_time))

                group_info.append(
                    (gid, people, currency, mode)
                )

            copy_rows(
                cur,
                "groups",
                [
                    "group_id", "group_name",
                    "base_currency", "settlement_mode",
                    "created_by", "created_at",
                ],
                groups,
            )

            copy_rows(
                cur,
                "group_members",
                ["group_id", "user_id", "joined_at"],
                members,
            )

            conn.commit()

            print(f"Generated {len(groups):,} groups")
            print(f"Generated {len(members):,} memberships")

            # Expenses
            generated = 0

            while generated < args.expenses:
                batch = min(
                    args.batch_size,
                    args.expenses - generated,
                )

                expense_ids = reserve_ids(
                    cur, "expenses", "expense_id", batch
                )

                if args.fast:
                    set_fast_triggers(cur, False)

                expenses = []
                payer_rows = []
                split_rows = []
                debt_rows = []

                for eid in expense_ids:
                    gid, people, currency, mode = (
                        rng.choice(group_info)
                    )

                    if rng.random() < 0.2:
                        currency = rng.choice(list(currencies))

                    minor_unit = currencies[currency]

                    payer = rng.choice(people)
                    category_id, category_name = (
                        rng.choice(categories)
                    )

                    amount = Decimal(
                        rng.randint(100, 5000)
                    )

                    if currency in ("JPY", "KRW"):
                        amount *= 10

                    expense_date = start_date + timedelta(
                        days=rng.randint(0, 730)
                    )

                    created_at = datetime.combine(
                        expense_date,
                        datetime.min.time(),
                        timezone.utc,
                    )

                    method = rng.choice(
                        ["equal", "equal", "ratio", "exact"]
                    )

                    splits = [
                        {
                            "user_id": uid,
                            "weight": (
                                Decimal(rng.randint(1, 4))
                                if method == "ratio"
                                else None
                            ),
                        }
                        for uid in people
                    ]

                    if method == "exact":
                        parts = random_parts(
                            amount, len(people), minor_unit, rng
                        )
                        for split, value in zip(splits, parts):
                            split["owed_amount"] = value

                    owed = compute_splits(
                        amount,
                        method,
                        splits,
                        minor_unit,
                    )

                    for split, value in zip(splits, owed):
                        split["owed_amount"] = value

                    payer_ids = [payer]

                    if rng.random() < 0.25:
                        others = [
                            uid for uid in people if uid != payer
                        ]
                        payer_ids.append(rng.choice(others))

                    paid_parts = random_parts(
                        amount, len(payer_ids), minor_unit, rng
                    )

                    payers = [
                        {
                            "user_id": uid,
                            "paid_amount": value,
                        }
                        for uid, value in zip(
                            payer_ids, paid_parts
                        )
                    ]

                    expenses.append(
                        (
                            eid, gid, category_name,
                            expense_date, currency,
                            amount, method, category_id,
                            payer, created_at, created_at,
                        )
                    )

                    for p in payers:
                        payer_rows.append((
                            eid,
                            p["user_id"],
                            p["paid_amount"],
                        ))

                    for split in splits:
                        split_rows.append(
                            (
                                eid,
                                split["user_id"],
                                split["owed_amount"],
                                split["weight"],
                            )
                        )

                    if mode == "original":
                        debts = generate_debts(
                            payers, splits
                        )

                        for debt in debts:
                            debt_rows.append(
                                (
                                    eid,
                                    debt["creditor_id"],
                                    debt["debtor_id"],
                                    debt["amount"],
                                )
                            )

                copy_rows(
                    cur,
                    "expenses",
                    [
                        "expense_id", "group_id", "title",
                        "expense_date", "currency", "amount",
                        "split_method", "category_id",
                        "created_by", "created_at",
                        "updated_at",
                    ],
                    expenses,
                )

                copy_rows(
                    cur,
                    "expense_payers",
                    ["expense_id", "user_id", "paid_amount"],
                    payer_rows,
                )

                copy_rows(
                    cur,
                    "expense_splits",
                    [
                        "expense_id", "user_id",
                        "owed_amount", "weight",
                    ],
                    split_rows,
                )

                copy_rows(
                    cur,
                    "debt_items",
                    [
                        "expense_id", "creditor_id",
                        "debtor_id", "amount",
                    ],
                    debt_rows,
                )

                generate_extra_records(
                    cur, rng, expenses, debt_rows,
                    group_info, currencies,
                )

                if args.fast:
                    validate_batch(cur, expense_ids)
                    cur.execute("SET CONSTRAINTS ALL IMMEDIATE")
                    set_fast_triggers(cur, True)
                    cur.execute("SET CONSTRAINTS ALL DEFERRED")

                conn.commit()

                generated += batch

                print(
                    f"Expenses: {generated:,}"
                    f" / {args.expenses:,}",
                    flush=True,
                )

    print("Data generation completed successfully!")


if __name__ == "__main__":
    main()
