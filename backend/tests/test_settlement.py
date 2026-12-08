"""Split and debt logic (backend: app/services/settlement.py).

Unit tests on the pure functions, a randomized check of their invariants, and
one test that writes generated rows to the database so rules R1/R2 judge them.
"""

import random
from decimal import Decimal as D

import pytest

from app.services.settlement import SplitError, compute_splits, generate_debts

U = [{"user_id": i} for i in range(1, 7)]  # split entries for users 1..6


# ── compute_splits ──────────────────────────────────────────────────────────

def test_equal_split_adds_up_and_gives_leftover_cent_to_first():
    assert compute_splits(D("100"), "equal", U[:3]) == [D("33.34"), D("33.33"), D("33.33")]


def test_equal_split_in_a_currency_without_decimals():
    assert compute_splits(D("1000"), "equal", U[:3], minor_unit=0) == [D("334"), D("333"), D("333")]


def test_ratio_split():
    splits = [{"user_id": 1, "weight": 1}, {"user_id": 2, "weight": 2}, {"user_id": 3, "weight": 2}]
    assert compute_splits(D("1000"), "ratio", splits) == [D("200"), D("400"), D("400")]


def test_ratio_split_rounding_goes_to_largest_remainder():
    splits = [{"user_id": 1, "weight": "1"}, {"user_id": 2, "weight": "2"}]  # 33.333.. / 66.666..
    assert compute_splits(D("100"), "ratio", splits) == [D("33.33"), D("66.67")]


def test_exact_split():
    splits = [{"user_id": 1, "owed_amount": "70.5"}, {"user_id": 2, "owed_amount": "29.5"}]
    assert compute_splits(D("100"), "exact", splits) == [D("70.5"), D("29.5")]


@pytest.mark.parametrize("amount,method,splits,minor_unit,message", [
    (D("100"), "exact", [{"user_id": 1}, {"user_id": 2, "owed_amount": 50}], 2, "needs an amount"),  # was HTTP 500
    (D("100"), "exact", [{"user_id": 1, "owed_amount": 60}, {"user_id": 2, "owed_amount": 50}], 2, "add up to 110"),
    (D("100"), "ratio", [{"user_id": 1, "weight": 1}, {"user_id": 2}], 2, "needs a weight"),
    (D("100"), "ratio", [{"user_id": 1, "weight": 0}], 2, "needs a weight"),
    (D("100"), "equal", [], 2, "at least one person"),
    (D("100"), "equal", [{"user_id": 1}, {"user_id": 1}], 2, "only once"),
    (D("100"), "random", U[:2], 2, "unknown split method"),
    (D("0"), "equal", U[:2], 2, "greater than 0"),
    (D("10.5"), "equal", U[:2], 0, "decimal places"),                       # half a yen
    (D("10.005"), "equal", U[:2], 2, "decimal places"),
    (D("10"), "exact", [{"user_id": 1, "owed_amount": "3.333"}, {"user_id": 2, "owed_amount": "6.667"}], 2, "decimal places"),
    (D("0.02"), "equal", U[:3], 2, "too small"),                            # someone would owe 0
    (D("2"), "equal", U[:3], 0, "too small"),
])
def test_compute_splits_rejects(amount, method, splits, minor_unit, message):
    with pytest.raises(SplitError, match=message):
        compute_splits(amount, method, splits, minor_unit)


# ── generate_debts ──────────────────────────────────────────────────────────

def pay(*pairs):
    return [{"user_id": u, "paid_amount": D(str(a))} for u, a in pairs]


def owe(*pairs):
    return [{"user_id": u, "owed_amount": D(str(a))} for u, a in pairs]


def debts(rows):
    return [(r["creditor_id"], r["debtor_id"], r["amount"]) for r in rows]


def test_single_payer_everyone_owes_the_payer_their_share():
    rows = generate_debts(pay((1, 300)), owe((1, 100), (2, 100), (3, 100)))
    assert debts(rows) == [(1, 2, D(100)), (1, 3, D(100))]


def test_payer_who_does_not_share():
    rows = generate_debts(pay((1, 90)), owe((2, 45), (3, 45)))
    assert debts(rows) == [(1, 2, D(45)), (1, 3, D(45))]


def test_several_payers_largest_debtor_pays_largest_creditor():
    # nets: 1:+45, 2:+5, 3:-25, 4:-25 -> 3 debts, not 4
    rows = generate_debts(pay((1, 70), (2, 30)), owe((1, 25), (2, 25), (3, 25), (4, 25)))
    assert debts(rows) == [(1, 3, D(25)), (1, 4, D(20)), (2, 4, D(5))]


def test_paying_exactly_your_share_creates_no_debt():
    assert generate_debts(pay((1, 50), (2, 50)), owe((1, 50), (2, 50))) == []


def test_totals_must_match():
    with pytest.raises(SplitError, match="total paid"):
        generate_debts(pay((1, 100)), owe((1, 50), (2, 40)))


# ── invariants on random expenses ───────────────────────────────────────────

def random_expense(rng: random.Random):
    """A random valid expense: (amount, payers, splits) with final amounts."""
    minor_unit = rng.choice([0, 2])
    unit = D(1).scaleb(-minor_unit)
    people = rng.sample(range(1, 9), rng.randint(1, 8))
    amount = D(rng.randint(len(people) * 2, 200_000)) * unit
    candidates = people + [9]  # user 9 may pay without sharing
    payer_ids = rng.sample(candidates, rng.randint(1, min(3, len(candidates))))
    paid = compute_splits(amount, "ratio", [{"user_id": u, "weight": rng.randint(1, 5)} for u in payer_ids], minor_unit)
    method = rng.choice(["equal", "ratio"])
    owed = compute_splits(amount, method, [{"user_id": u, "weight": rng.randint(1, 9)} for u in people], minor_unit)
    payers = [{"user_id": u, "paid_amount": a} for u, a in zip(payer_ids, paid)]
    splits = [{"user_id": u, "owed_amount": a} for u, a in zip(people, owed)]
    return amount, payers, splits


def test_invariants_on_500_random_expenses():
    rng = random.Random(115)  # fixed seed: same cases every run
    for _ in range(500):
        amount, payers, splits = random_expense(rng)
        assert sum(p["paid_amount"] for p in payers) == amount == sum(s["owed_amount"] for s in splits)
        rows = generate_debts(payers, splits)

        net = {}
        for p in payers:
            net[p["user_id"]] = net.get(p["user_id"], 0) + p["paid_amount"]
        for s in splits:
            net[s["user_id"]] = net.get(s["user_id"], 0) - s["owed_amount"]
        got = {u: D(0) for u in net}
        for r in rows:
            assert r["amount"] > 0 and r["creditor_id"] != r["debtor_id"]
            got[r["creditor_id"]] += r["amount"]
            got[r["debtor_id"]] -= r["amount"]
        assert got == net                                                    # what rule R2 checks
        pairs = [(r["creditor_id"], r["debtor_id"]) for r in rows]
        assert len(pairs) == len(set(pairs))                                 # UNIQUE in debt_items
        movers = sum(1 for n in net.values() if n != 0)
        assert len(rows) <= max(movers - 1, 0)


# ── the database agrees (rules R1 and R2 at COMMIT) ─────────────────────────

def test_database_accepts_generated_debts(client, db, make_user, make_group):
    users = [make_user(f"m{i}") for i in range(9)]
    gid = make_group(users[0])
    for u in users[1:]:
        assert client.post(f"/api/groups/{gid}/members/me", headers=u["headers"]).status_code == 204
    real_id = {i + 1: u["user_id"] for i, u in enumerate(users)}  # random_expense uses ids 1..9

    rng = random.Random(2026)
    for _ in range(40):
        amount, payers, splits = random_expense(rng)
        rows = generate_debts(payers, splits)
        with db.transaction():  # deferred rules R1/R2 run when this block commits
            eid = db.execute(
                """
                INSERT INTO expenses (group_id, title, expense_date, currency, amount, split_method, created_by)
                VALUES (%s, 'random', CURRENT_DATE, 'TWD', %s, 'exact', %s) RETURNING expense_id
                """,
                (gid, amount, real_id[1]),
            ).fetchone()["expense_id"]
            for p in payers:
                db.execute("INSERT INTO expense_payers VALUES (%s, %s, %s)", (eid, real_id[p["user_id"]], p["paid_amount"]))
            for s in splits:
                db.execute("INSERT INTO expense_splits (expense_id, user_id, owed_amount) VALUES (%s, %s, %s)",
                           (eid, real_id[s["user_id"]], s["owed_amount"]))
            for r in rows:
                db.execute("INSERT INTO debt_items (expense_id, creditor_id, debtor_id, amount) VALUES (%s, %s, %s, %s)",
                           (eid, real_id[r["creditor_id"]], real_id[r["debtor_id"]], r["amount"]))
