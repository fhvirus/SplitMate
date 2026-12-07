"""Split and settlement logic.

compute_splits     done   amount + method -> owed amount per person (cent-exact)
generate_debts     TODO   original mode: payers/splits -> debt_items rows
suggest_repayments TODO   both modes: who should pay whom
"""

from decimal import ROUND_DOWN, Decimal

CENT = Decimal("0.01")


def _distribute(amount: Decimal, weights: list[Decimal]) -> list[Decimal]:
    """Split `amount` by `weights`, rounding down to cents, then hand the
    leftover cents to the largest remainders so the parts sum exactly."""
    total = sum(weights)
    raw = [amount * w / total for w in weights]
    parts = [r.quantize(CENT, rounding=ROUND_DOWN) for r in raw]
    leftover = int((amount - sum(parts)) / CENT)
    order = sorted(range(len(raw)), key=lambda i: raw[i] - parts[i], reverse=True)
    for i in order[:leftover]:
        parts[i] += CENT
    return parts


def compute_splits(amount: Decimal, method: str, splits: list[dict]) -> list[Decimal]:
    """Return owed_amount for each entry of `splits` (same order).

    splits: [{"user_id": .., "owed_amount": .., "weight": ..}, ...]
      equal -> ignores owed_amount/weight
      ratio -> uses weight
      exact -> uses owed_amount as given (DB rule R1 checks the total)
    """
    if method == "equal":
        return _distribute(amount, [Decimal(1)] * len(splits))
    if method == "ratio":
        return _distribute(amount, [Decimal(s["weight"]) for s in splits])
    if method == "exact":
        return [Decimal(s["owed_amount"]) for s in splits]
    raise ValueError(f"unknown split method: {method}")


def generate_debts(payers: list[dict], splits: list[dict]) -> list[dict]:
    """TODO (original mode). Turn one expense into debt_items rows.

    For each user: net = paid - owed. Users with net < 0 owe, net > 0 are owed.
    Pair debtors with creditors (e.g. each debtor's share spread over creditors
    in proportion to how much each creditor over-paid) so that, per user,
    sum(owed to them) - sum(owed by them) == net. DB rule R2 enforces this.

    Returns: [{"creditor_id": .., "debtor_id": .., "amount": Decimal}, ...]
    """
    raise NotImplementedError


def suggest_repayments(balances: list[dict]) -> list[dict]:
    """TODO. Simplified mode: greedy-match the largest debtor with the largest
    creditor, per currency, to minimize the number of payments.
    Original mode: list unpaid rows of v_debt_status instead.
    """
    raise NotImplementedError
