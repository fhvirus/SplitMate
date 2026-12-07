"""Small helpers for spec tests."""

from decimal import Decimal


def money(x) -> Decimal:
    """Amounts may come back as strings ("33.34") or numbers; compare as Decimal."""
    return Decimal(str(x))


def post_expense(client, user, group, *, amount="300", method="equal", payers=None, splits=None,
                 currency="TWD", title="Dinner", date="2026-12-01"):
    """POST an expense. payers/splits: [(User, amount_or_None), ...]."""
    payers = payers or [(user, amount)]
    body = {
        "title": title,
        "expense_date": date,
        "currency": currency,
        "amount": amount,
        "split_method": method,
        "payers": [{"user_id": u.id, "paid_amount": a} for u, a in payers],
        "splits": [{"user_id": u.id, "owed_amount": a} for u, a in (splits or [])],
    }
    return client.post(f"/api/groups/{group['group_id']}/expenses", json=body, headers=user.headers)
