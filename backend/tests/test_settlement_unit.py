"""Pure-Python logic in services/settlement.py (no database needed)."""

from decimal import Decimal as D

import pytest

from app.services.settlement import compute_splits, generate_debts

from .markers import spec


def test_equal_split_sums_exactly():
    parts = compute_splits(D("100"), "equal", [{}, {}, {}])
    assert sum(parts) == D("100")
    assert sorted(parts) == [D("33.33"), D("33.33"), D("33.34")]


def test_ratio_split():
    parts = compute_splits(D("100"), "ratio", [{"weight": 1}, {"weight": 3}])
    assert parts == [D("25.00"), D("75.00")]


def test_exact_split_passes_through():
    parts = compute_splits(D("100"), "exact", [{"owed_amount": "40"}, {"owed_amount": "60"}])
    assert parts == [D("40"), D("60")]


def test_unknown_method():
    with pytest.raises(ValueError):
        compute_splits(D("1"), "random", [{}])


def _net(debts, payers, splits):
    """Per user: (paid - owed) must equal (owed to them - owed by them). DB rule R2."""
    net = {}
    for p in payers:
        net[p["user_id"]] = net.get(p["user_id"], 0) + p["paid_amount"]
    for s in splits:
        net[s["user_id"]] = net.get(s["user_id"], 0) - s["owed_amount"]
    for d in debts:
        net[d["creditor_id"]] = net.get(d["creditor_id"], 0) - d["amount"]
        net[d["debtor_id"]] = net.get(d["debtor_id"], 0) + d["amount"]
    return {u: v for u, v in net.items() if v != 0}


@spec
def test_generate_debts_one_payer():
    payers = [{"user_id": 1, "paid_amount": D("300")}]
    splits = [{"user_id": u, "owed_amount": D("100")} for u in (1, 2, 3)]
    debts = generate_debts(payers, splits)
    assert _net(debts, payers, splits) == {}
    assert {(d["creditor_id"], d["debtor_id"], d["amount"]) for d in debts} == {(1, 2, D("100")), (1, 3, D("100"))}


@spec
def test_generate_debts_two_payers_balances_everyone():
    payers = [{"user_id": 1, "paid_amount": D("200")}, {"user_id": 2, "paid_amount": D("100")}]
    splits = [{"user_id": u, "owed_amount": D("100")} for u in (1, 2, 3)]
    debts = generate_debts(payers, splits)
    assert _net(debts, payers, splits) == {}
    assert all(d["amount"] > 0 and d["creditor_id"] != d["debtor_id"] for d in debts)
