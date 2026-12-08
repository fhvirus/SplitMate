"""Request/response models. FastAPI validates requests against these and shows them in /docs."""

import re
from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

Money = Decimal  # sent as strings/numbers, stored as NUMERIC(14,2)
CurrencyCode = str


# ── auth ──
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def password_problem(password: str) -> str | None:
    """Why a new password is not allowed, or None. Used by register, password
    change and the demo seed. bcrypt only reads the first 72 BYTES, so a longer
    password would match anything with the same start; Chinese characters are
    3 bytes each in UTF-8."""
    if len(password) < 8:
        return "must be at least 8 characters"
    if len(password.encode()) > 72:
        return "is too long: at most 72 bytes (72 letters/digits, or 24 Chinese characters)"
    return None


def _check_password(v: str) -> str:
    problem = password_problem(v)
    if problem:
        raise ValueError(problem)
    return v


class RegisterIn(BaseModel):
    user_name: str = Field(min_length=1, max_length=30)
    email: str = Field(max_length=100)
    password: str

    _password = field_validator("password")(_check_password)

    @field_validator("user_name", "email")
    @classmethod
    def strip(cls, v: str) -> str:
        return v.strip()

    @field_validator("email")
    @classmethod
    def valid_email(cls, v: str) -> str:
        if not EMAIL_RE.match(v):
            raise ValueError("not a valid email address (e.g. name@example.com)")
        return v


class LoginIn(BaseModel):
    email: str
    password: str


class PasswordChangeIn(BaseModel):
    old_password: str
    new_password: str

    _new_password = field_validator("new_password")(_check_password)


class UserOut(BaseModel):
    user_id: int
    user_name: str
    email: str
    role: Literal["user", "operator"]
    status: Literal["active", "suspended", "deleted"]


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


# ── reference data ──
class CurrencyOut(BaseModel):
    code: str
    name: str
    minor_unit: int
    is_active: bool


class CategoryOut(BaseModel):
    category_id: int
    name: str
    is_active: bool


# ── groups ──
class GroupIn(BaseModel):
    group_name: str = Field(min_length=1, max_length=50)
    base_currency: CurrencyCode = "TWD"
    settlement_mode: Literal["original", "simplified"] = "original"


class GroupOut(BaseModel):
    group_id: UUID
    group_name: str
    base_currency: str
    settlement_mode: str
    mode_switched_at: datetime | None
    created_at: datetime
    member_count: int


# ── expenses ──
class PayerIn(BaseModel):
    user_id: int
    paid_amount: Money = Field(gt=0)


class SplitIn(BaseModel):
    user_id: int
    owed_amount: Money | None = Field(default=None, gt=0)  # required for 'exact'
    weight: Decimal | None = Field(default=None, gt=0)     # required for 'ratio'


class ExpenseIn(BaseModel):
    title: str = Field(min_length=1, max_length=50)
    expense_date: date
    currency: CurrencyCode
    amount: Money = Field(gt=0)
    split_method: Literal["equal", "ratio", "exact"]
    category_id: int | None = None
    notes: str | None = Field(default=None, max_length=255)
    payers: list[PayerIn] = Field(min_length=1)
    splits: list[SplitIn] = Field(min_length=1)


class ExpenseUpdateIn(ExpenseIn):
    version: int  # optimistic locking: the version the client last saw


# ── repayments / exchanges / transfers ──
class AllocationIn(BaseModel):
    debt_id: int
    paid_amount: Money = Field(gt=0)     # in the repayment's currency
    applied_amount: Money = Field(gt=0)  # in the debt's currency


class RepaymentIn(BaseModel):
    payer_id: int
    payee_id: int
    currency: CurrencyCode
    amount: Money = Field(gt=0)
    repayment_date: date
    notes: str | None = Field(default=None, max_length=255)
    allocations: list[AllocationIn] = []  # required in original-mode groups


class RepaymentUpdateIn(RepaymentIn):
    version: int


class ExchangeIn(BaseModel):
    user_a_id: int
    user_b_id: int
    from_currency: CurrencyCode
    from_amount: Money = Field(gt=0)
    to_currency: CurrencyCode
    to_amount: Money = Field(gt=0)
    rate_source: Literal["market", "manual"]
    exchange_date: date


class TransferIn(BaseModel):
    source_group_id: UUID
    target_group_id: UUID
    debtor_id: int
    creditor_id: int
    source: RepaymentIn  # repayment created in the source group
    target_title: str = Field(default="Moved debt", max_length=50)
    target_currency: CurrencyCode
    target_amount: Money = Field(gt=0)
    target_date: date


# ── operator ──
class UserStatusIn(BaseModel):
    status: Literal["active", "suspended"]


class RateIn(BaseModel):
    base_code: CurrencyCode
    quote_code: CurrencyCode
    rate_date: date
    rate: Decimal = Field(gt=0)
    source: str = "manual"
