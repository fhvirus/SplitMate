"""Request/response models. FastAPI validates requests against these and shows them in /docs."""

import re
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

# Limits match the DB columns, so too-large input is a 422, not a DB error (500).
Money = Annotated[Decimal, Field(gt=0, lt=Decimal("1e12"))]   # NUMERIC(14,2); sent/returned as strings
Weight = Annotated[Decimal, Field(gt=0, lt=Decimal("1e6"), decimal_places=4)]   # NUMERIC(10,4): more decimals would be rounded
Id = Annotated[int, Field(ge=1, le=2**63 - 1)]                # BIGINT id (user, debt, …)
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


class AuditOut(BaseModel):
    log_id: int
    actor_id: int
    actor_name: str
    entity_type: str
    entity_id: str
    action: str
    summary: dict | None
    acted_at: datetime


class RecordOut(BaseModel):
    type: Literal["expense", "repayment", "exchange"]
    record_id: int
    group_id: UUID
    group_name: str
    record_date: date
    title: str | None          # expense title; repayment / exchange notes are not shown here
    currency: str              # exchange: the "from" currency
    amount: Decimal            # exchange: the "from" amount
    my_net: Decimal | None     # how this record moves my balance: + = paid more than my share / repaid someone; None for exchanges
    is_deleted: bool


# ── expenses ──
class PayerIn(BaseModel):
    user_id: Id
    paid_amount: Money


class SplitIn(BaseModel):
    user_id: Id
    owed_amount: Money | None = None  # required for 'exact'
    weight: Weight | None = None      # required for 'ratio'


class ExpenseIn(BaseModel):
    title: str = Field(min_length=1, max_length=50)
    expense_date: date
    currency: CurrencyCode
    amount: Money
    split_method: Literal["equal", "ratio", "exact"]
    category_id: int | None = Field(default=None, ge=1, le=32767)  # SMALLINT
    notes: str | None = Field(default=None, max_length=255)
    payers: list[PayerIn] = Field(min_length=1)
    splits: list[SplitIn] = Field(min_length=1)


class ExpenseUpdateIn(ExpenseIn):
    version: int  # optimistic locking: the version the client last saw


class PayerOut(BaseModel):
    user_id: int
    paid_amount: Decimal


class SplitOut(BaseModel):
    user_id: int
    owed_amount: Decimal
    weight: Decimal | None  # only for 'ratio'


class DebtOut(BaseModel):
    debt_id: int
    creditor_id: int
    debtor_id: int
    amount: Decimal
    settled: Decimal
    remaining: Decimal
    status: Literal["unpaid", "partial", "settled"]


class GroupDebtOut(DebtOut):
    expense_id: int
    expense_title: str
    expense_date: date
    currency: str


class BalanceOut(BaseModel):
    user_id: int
    currency: str
    balance: Decimal  # positive = the group owes this member


class TotalOut(BaseModel):
    user_id: int
    amount_in_base: Decimal | None  # None: some currency has no stored rate yet


class GroupBalancesOut(BaseModel):
    base_currency: str
    balances: list[BalanceOut]
    totals: list[TotalOut]
    rate_date: date | None  # oldest rate used; None if everything is in the base currency


class SuggestionOut(BaseModel):
    payer_id: int
    payee_id: int
    currency: str
    amount: Decimal
    debt_ids: list[int]  # original mode: the debts to allocate to, oldest first; [] in simplified mode


class ExpenseOut(BaseModel):
    expense_id: int
    group_id: UUID
    title: str
    expense_date: date
    currency: str
    amount: Decimal
    split_method: str
    category_id: int | None
    category: str | None
    notes: str | None
    transfer_id: UUID | None
    created_by: int
    created_at: datetime
    updated_at: datetime
    version: int
    is_deleted: bool
    has_repayments: bool  # True -> only title/date/category/notes can change (decision D1)
    payers: list[PayerOut]
    splits: list[SplitOut]


class ExpenseDetailOut(ExpenseOut):
    debts: list[DebtOut]  # original mode only; empty for deleted expenses


# ── repayments / exchanges / transfers ──
class AllocationIn(BaseModel):
    debt_id: Id
    paid_amount: Money     # in the repayment's currency
    applied_amount: Money  # in the debt's currency (rate = applied / paid)


class RepaymentIn(BaseModel):
    payer_id: Id
    payee_id: Id
    currency: CurrencyCode
    amount: Money
    repayment_date: date
    notes: str | None = Field(default=None, max_length=255)
    allocations: list[AllocationIn] = []  # original mode: required; simplified mode: must be empty


class RepaymentUpdateIn(RepaymentIn):
    version: int


class AllocationOut(BaseModel):
    debt_id: int
    expense_id: int
    expense_title: str
    debt_currency: str
    paid_amount: Decimal
    applied_amount: Decimal


class RepaymentOut(BaseModel):
    repayment_id: int
    group_id: UUID
    payer_id: int
    payee_id: int
    currency: str
    amount: Decimal
    repayment_date: date
    notes: str | None
    transfer_id: UUID | None
    created_by: int
    created_at: datetime
    updated_at: datetime
    version: int
    is_deleted: bool
    allocations: list[AllocationOut]


class ExchangeIn(BaseModel):
    user_a_id: int
    user_b_id: int
    from_currency: CurrencyCode
    from_amount: Money
    to_currency: CurrencyCode
    to_amount: Money
    rate_source: Literal["market", "manual"]
    exchange_date: date


class ExchangeOut(ExchangeIn):
    exchange_id: int
    group_id: UUID
    rate: Decimal  # to_amount / from_amount, derived (not stored)
    created_by: int
    created_at: datetime
    version: int
    is_deleted: bool


class TransferIn(BaseModel):
    source_group_id: UUID
    target_group_id: UUID
    debtor_id: int
    creditor_id: int
    source: RepaymentIn  # repayment created in the source group
    target_title: str = Field(default="Moved debt", max_length=50)
    target_currency: CurrencyCode
    target_amount: Money
    target_date: date


# ── operator ──
class UserStatusIn(BaseModel):
    status: Literal["active", "suspended"]


class CurrencyIn(BaseModel):
    code: str = Field(pattern=r"^[A-Z]{3}$")
    name: str = Field(min_length=1, max_length=50)
    minor_unit: int = Field(default=2, ge=0, le=2)  # money columns are NUMERIC(14,2)


class CurrencyUpdateIn(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=50)
    is_active: bool | None = None


class CategoryIn(BaseModel):
    name: str = Field(min_length=1, max_length=30)


class RateIn(BaseModel):
    base_code: CurrencyCode
    quote_code: CurrencyCode
    rate_date: date
    rate: Decimal = Field(gt=0, lt=Decimal("1e10"), decimal_places=8)  # NUMERIC(18,8)
    source: str = Field(default="manual", max_length=30)
