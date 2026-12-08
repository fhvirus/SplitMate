"""Split and settlement logic (pure functions: no database access).

compute_splits     done   amount + method -> owed amount per person (exact to the currency's smallest unit)
generate_debts     done   original mode: who paid / who owes -> debt_items rows
suggest_repayments done   simplified mode: who should pay whom, per currency

Money is Decimal everywhere. `minor_unit` is currencies.minor_unit: the number
of decimals the currency uses (TWD 2, JPY 0). The DB stores NUMERIC(14,2), so
at most 2 decimals can be kept.
"""

from decimal import ROUND_DOWN, Decimal


class SplitError(ValueError):
    """Input that can't be split. Routers turn it into HTTP 422 with this message."""


def quantum(minor_unit: int) -> Decimal:
    """Smallest amount of a currency: 2 -> 0.01, 0 -> 1."""
    return Decimal(1).scaleb(-minor_unit)


def check_precision(value: Decimal, minor_unit: int, what: str) -> None:
    """Reject amounts with more decimals than the currency has (e.g. 10.5 JPY)."""
    if Decimal(value) != Decimal(value).quantize(quantum(minor_unit)):
        raise SplitError(f"{what} {value} has more than {minor_unit} decimal places for this currency")


def _distribute(amount: Decimal, weights: list[Decimal], unit: Decimal) -> list[Decimal]:
    """Split `amount` by `weights`, rounding each part down to `unit`, then give
    the leftover units to the parts with the largest remainders (ties: earlier
    entry first), so the parts always add up to exactly `amount`."""
    total = sum(weights)
    raw = [amount * w / total for w in weights]
    parts = [r.quantize(unit, rounding=ROUND_DOWN) for r in raw]
    leftover = int((amount - sum(parts)) / unit)
    order = sorted(range(len(raw)), key=lambda i: raw[i] - parts[i], reverse=True)  # stable
    for i in order[:leftover]:
        parts[i] += unit
    return parts


def compute_splits(amount: Decimal, method: str, splits: list[dict], minor_unit: int = 2) -> list[Decimal]:
    """Return owed_amount for each entry of `splits` (same order).

    splits: [{"user_id": .., "owed_amount": .., "weight": ..}, ...]
      equal -> everyone the same; owed_amount/weight ignored
      ratio -> by weight (each > 0); owed_amount ignored
      exact -> owed_amount as given; must add up to `amount`
    Raises SplitError with a message for the user if the input can't be split.
    """
    amount = Decimal(amount)
    if not splits:
        raise SplitError("at least one person must share the expense")
    users = [s["user_id"] for s in splits]
    if len(set(users)) != len(users):
        raise SplitError("each person can appear only once in the split")
    if amount <= 0:
        raise SplitError("amount must be greater than 0")
    check_precision(amount, minor_unit, "amount")
    unit = quantum(minor_unit)

    if method == "equal":
        parts = _distribute(amount, [Decimal(1)] * len(splits), unit)
    elif method == "ratio":
        weights = [s.get("weight") for s in splits]
        if any(w is None or Decimal(w) <= 0 for w in weights):
            raise SplitError("a ratio split needs a weight greater than 0 for every person")
        parts = _distribute(amount, [Decimal(w) for w in weights], unit)
    elif method == "exact":
        owed = [s.get("owed_amount") for s in splits]
        if any(o is None or Decimal(o) <= 0 for o in owed):
            raise SplitError("an exact split needs an amount greater than 0 for every person")
        parts = [Decimal(o) for o in owed]
        for p in parts:
            check_precision(p, minor_unit, "split amount")
        if sum(parts) != amount:
            raise SplitError(f"split amounts add up to {sum(parts)}, but the expense is {amount}")
    else:
        raise SplitError(f"unknown split method: {method}")

    if any(p <= 0 for p in parts):  # e.g. 0.02 split equally among 3 people
        raise SplitError("the amount is too small to give everyone a share")
    return parts


def check_payers(amount: Decimal, payers: list[dict], minor_unit: int = 2) -> None:
    """Payers: at least one, nobody twice, amounts in the currency's decimals,
    and they add up to the expense amount (DB rule R1 checks it again)."""
    if not payers:
        raise SplitError("at least one person must pay")
    users = [p["user_id"] for p in payers]
    if len(set(users)) != len(users):
        raise SplitError("each person can appear only once among the payers")
    for p in payers:
        check_precision(p["paid_amount"], minor_unit, "paid amount")
    total = sum(Decimal(p["paid_amount"]) for p in payers)
    if total != Decimal(amount):
        raise SplitError(f"payers paid {total} in total, but the expense is {amount}")


def generate_debts(payers: list[dict], splits: list[dict]) -> list[dict]:
    """Original mode: turn one expense into debt_items rows.

    payers: [{"user_id", "paid_amount"}], splits: [{"user_id", "owed_amount"}]
    (amounts already final, e.g. from compute_splits).

    Each person's net = paid - owed. Those with net > 0 are owed money
    (creditors), those with net < 0 owe money (debtors). Greedy matching: the
    debtor who owes most pays the creditor who is owed most, as much as
    possible, then move on. Properties (checked by tests and by DB rule R2):
      * per person, (owed to them) - (owed by them) == net, exactly
      * at most one debt per (creditor, debtor) pair (UNIQUE in debt_items)
      * at most (#creditors + #debtors - 1) debts
      * someone who paid exactly their own share gets no debt
    With a single payer (the usual case) this is simply: every other sharer
    owes the payer their share.

    Returns [{"creditor_id", "debtor_id", "amount": Decimal}, ...], sorted by
    creditor then debtor so the result is deterministic.
    """
    net: dict[int, Decimal] = {}
    for p in payers:
        net[p["user_id"]] = net.get(p["user_id"], Decimal(0)) + Decimal(p["paid_amount"])
    for s in splits:
        net[s["user_id"]] = net.get(s["user_id"], Decimal(0)) - Decimal(s["owed_amount"])
    if sum(net.values()) != 0:
        raise SplitError("total paid must equal total owed")
    return _match(net)


def _match(net: dict[int, Decimal]) -> list[dict]:
    """Greedy: the one who owes most pays the one owed most, as much as
    possible, then move on. `net` must add up to 0. Sorted by creditor, debtor."""
    # largest first; user_id breaks ties so equal inputs give equal outputs
    creditors = sorted(([u, n] for u, n in net.items() if n > 0), key=lambda x: (-x[1], x[0]))
    debtors = sorted(([u, -n] for u, n in net.items() if n < 0), key=lambda x: (-x[1], x[0]))

    debts = []
    i = j = 0
    while i < len(creditors) and j < len(debtors):
        amount = min(creditors[i][1], debtors[j][1])
        debts.append({"creditor_id": creditors[i][0], "debtor_id": debtors[j][0], "amount": amount})
        creditors[i][1] -= amount
        debtors[j][1] -= amount
        if creditors[i][1] == 0:
            i += 1
        if debtors[j][1] == 0:
            j += 1
    return sorted(debts, key=lambda d: (d["creditor_id"], d["debtor_id"]))


def suggest_repayments(balances: list[dict]) -> list[dict]:
    """Simplified mode (decision D3): per currency, who should pay whom so that
    everyone ends at 0, with few payments (same greedy matching as generate_debts).

    balances: [{"user_id", "currency", "balance"}] (positive = is owed money);
    each currency must add up to 0, as v_member_balances does.
    Returns [{"payer_id", "payee_id", "currency", "amount"}], by currency, payee, payer.
    """
    by_currency: dict[str, dict[int, Decimal]] = {}
    for b in balances:
        by_currency.setdefault(b["currency"], {})[b["user_id"]] = Decimal(b["balance"])
    out = []
    for currency in sorted(by_currency):
        net = by_currency[currency]
        if sum(net.values()) != 0:  # can't happen with v_member_balances; never suggest a wrong payment
            raise ValueError(f"{currency} balances add up to {sum(net.values())}, not 0")
        out += [{"payer_id": d["debtor_id"], "payee_id": d["creditor_id"], "currency": currency, "amount": d["amount"]}
                for d in _match(net)]
    return out
