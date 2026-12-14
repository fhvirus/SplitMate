-- SplitMate relational schema (PostgreSQL 16+)
-- Run order: schema.sql -> constraints.sql -> indexes.sql
--
-- Conventions
--   * No hard deletes on business records: users.status / is_deleted flags instead.
--   * FKs are NO ACTION (the default; a referenced row can't be deleted), except detail rows that cannot exist without
--     their parent (expense_payers, expense_splits, debt_items, and
--     repayment_allocations -> repayments), which CASCADE.
--   * Money is NUMERIC(14,2); rates are NUMERIC(18,8).
--   * Values that can be computed from other columns are NOT stored
--     (see docs/schema-changes.md).

BEGIN;

-- ─────────────────────────── reference data (operator-maintained) ───────────

CREATE TABLE currencies (
    code        CHAR(3)      PRIMARY KEY CHECK (code ~ '^[A-Z]{3}$'),  -- ISO 4217
    name        VARCHAR(50)  NOT NULL,
    minor_unit  SMALLINT     NOT NULL DEFAULT 2 CHECK (minor_unit BETWEEN 0 AND 2),  -- money columns keep 2 decimals
    is_active   BOOLEAN      NOT NULL DEFAULT TRUE
);

-- Daily market reference rates: 1 base = rate quote.
CREATE TABLE exchange_rates (
    base_code   CHAR(3)       NOT NULL REFERENCES currencies(code) ON UPDATE CASCADE,
    quote_code  CHAR(3)       NOT NULL REFERENCES currencies(code) ON UPDATE CASCADE,
    rate_date   DATE          NOT NULL,
    rate        NUMERIC(18,8) NOT NULL CHECK (rate > 0),
    source      VARCHAR(30)   NOT NULL DEFAULT 'ECB',
    fetched_at  TIMESTAMPTZ   NOT NULL DEFAULT now(),
    PRIMARY KEY (base_code, quote_code, rate_date),
    CHECK (base_code <> quote_code)
);

CREATE TABLE categories (
    category_id SMALLSERIAL  PRIMARY KEY,
    name        VARCHAR(30)  NOT NULL UNIQUE,
    is_active   BOOLEAN      NOT NULL DEFAULT TRUE
);

-- ─────────────────────────── accounts & groups ──────────────────────────────

CREATE TABLE users (
    user_id       BIGSERIAL     PRIMARY KEY,
    user_name     VARCHAR(30)   NOT NULL,
    email         VARCHAR(100)  NOT NULL UNIQUE,
    password_hash VARCHAR(255)  NOT NULL,
    role          VARCHAR(10)   NOT NULL DEFAULT 'user'
                  CHECK (role IN ('user', 'operator')),
    status        VARCHAR(10)   NOT NULL DEFAULT 'active'
                  CHECK (status IN ('active', 'suspended', 'deleted')),
    created_at    TIMESTAMPTZ   NOT NULL DEFAULT now()
);

CREATE TABLE groups (
    group_id         UUID         PRIMARY KEY DEFAULT gen_random_uuid(),
    group_name       VARCHAR(50)  NOT NULL,
    base_currency    CHAR(3)      NOT NULL REFERENCES currencies(code) ON UPDATE CASCADE,
    settlement_mode  VARCHAR(10)  NOT NULL DEFAULT 'original'
                     CHECK (settlement_mode IN ('original', 'simplified')),
    mode_switched_at TIMESTAMPTZ,                       -- set once, when original -> simplified
    created_by       BIGINT       NOT NULL REFERENCES users(user_id),
    created_at       TIMESTAMPTZ  NOT NULL DEFAULT now(),
    CHECK (settlement_mode = 'simplified' OR mode_switched_at IS NULL)
);

CREATE TABLE group_members (
    group_id   UUID         NOT NULL REFERENCES groups(group_id),
    user_id    BIGINT       NOT NULL REFERENCES users(user_id),
    joined_at  TIMESTAMPTZ  NOT NULL DEFAULT now(),
    left_at    TIMESTAMPTZ,                             -- NULL = current member; re-join clears it
    PRIMARY KEY (group_id, user_id),
    CHECK (left_at IS NULL OR left_at >= joined_at)
);

-- ─────────────────────────── cross-group transfer ───────────────────────────
-- One row per transfer. It owns exactly one repayment (in source group) and
-- one expense (in target group), linked back via transfer_id (UNIQUE there).

CREATE TABLE debt_transfers (
    transfer_id      UUID         PRIMARY KEY DEFAULT gen_random_uuid(),
    source_group_id  UUID         NOT NULL REFERENCES groups(group_id),
    target_group_id  UUID         NOT NULL REFERENCES groups(group_id),
    debtor_id        BIGINT       NOT NULL REFERENCES users(user_id),  -- pays in source, owes in target
    creditor_id      BIGINT       NOT NULL REFERENCES users(user_id),  -- receives in source, pays in target
    created_by       BIGINT       NOT NULL REFERENCES users(user_id),
    created_at       TIMESTAMPTZ  NOT NULL DEFAULT now(),
    CHECK (source_group_id <> target_group_id),
    CHECK (debtor_id <> creditor_id)
);

-- ─────────────────────────── expenses ───────────────────────────────────────

CREATE TABLE expenses (
    expense_id    BIGSERIAL     PRIMARY KEY,
    group_id      UUID          NOT NULL REFERENCES groups(group_id),
    title         VARCHAR(50)   NOT NULL,
    expense_date  DATE          NOT NULL,
    currency      CHAR(3)       NOT NULL REFERENCES currencies(code) ON UPDATE CASCADE,
    amount        NUMERIC(14,2) NOT NULL CHECK (amount > 0),
    -- split_method moved here from expense_splits (it is a property of the expense: 2NF fix)
    split_method  VARCHAR(10)   NOT NULL CHECK (split_method IN ('equal', 'ratio', 'exact')),
    category_id   SMALLINT      REFERENCES categories(category_id),
    notes         VARCHAR(255),
    transfer_id   UUID          UNIQUE REFERENCES debt_transfers(transfer_id),
    created_by    BIGINT        NOT NULL REFERENCES users(user_id),
    created_at    TIMESTAMPTZ   NOT NULL DEFAULT now(),
    updated_at    TIMESTAMPTZ   NOT NULL DEFAULT now(),
    version       INTEGER       NOT NULL DEFAULT 1,     -- optimistic locking for concurrent edits
    is_deleted    BOOLEAN       NOT NULL DEFAULT FALSE
);

CREATE TABLE expense_payers (
    expense_id   BIGINT        NOT NULL REFERENCES expenses(expense_id) ON DELETE CASCADE,
    user_id      BIGINT        NOT NULL REFERENCES users(user_id),
    paid_amount  NUMERIC(14,2) NOT NULL CHECK (paid_amount > 0),
    PRIMARY KEY (expense_id, user_id)
);

CREATE TABLE expense_splits (
    expense_id   BIGINT        NOT NULL REFERENCES expenses(expense_id) ON DELETE CASCADE,
    user_id      BIGINT        NOT NULL REFERENCES users(user_id),
    owed_amount  NUMERIC(14,2) NOT NULL CHECK (owed_amount > 0),
    weight       NUMERIC(10,4) CHECK (weight > 0),      -- input for 'ratio' split; NULL otherwise
    PRIMARY KEY (expense_id, user_id)
);

-- Original-mode debts generated from one expense (creditor <- debtor).
-- Currency is the expense's currency (not stored again).
-- Status is NOT stored: it is derived from repayment_allocations (v_debt_status).
CREATE TABLE debt_items (
    debt_id      BIGSERIAL     PRIMARY KEY,
    expense_id   BIGINT        NOT NULL REFERENCES expenses(expense_id) ON DELETE CASCADE,
    creditor_id  BIGINT        NOT NULL REFERENCES users(user_id),
    debtor_id    BIGINT        NOT NULL REFERENCES users(user_id),
    amount       NUMERIC(14,2) NOT NULL CHECK (amount > 0),
    CHECK (creditor_id <> debtor_id),
    UNIQUE (expense_id, creditor_id, debtor_id)
);

-- ─────────────────────────── repayments & exchanges ─────────────────────────

CREATE TABLE repayments (
    repayment_id    BIGSERIAL     PRIMARY KEY,
    group_id        UUID          NOT NULL REFERENCES groups(group_id),
    payer_id        BIGINT        NOT NULL REFERENCES users(user_id),
    payee_id        BIGINT        NOT NULL REFERENCES users(user_id),
    currency        CHAR(3)       NOT NULL REFERENCES currencies(code) ON UPDATE CASCADE,
    amount          NUMERIC(14,2) NOT NULL CHECK (amount > 0),
    repayment_date  DATE          NOT NULL,
    notes           VARCHAR(255),
    transfer_id     UUID          UNIQUE REFERENCES debt_transfers(transfer_id),
    created_by      BIGINT        NOT NULL REFERENCES users(user_id),
    created_at      TIMESTAMPTZ   NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ   NOT NULL DEFAULT now(),
    version         INTEGER       NOT NULL DEFAULT 1,
    is_deleted      BOOLEAN       NOT NULL DEFAULT FALSE,
    CHECK (payer_id <> payee_id)
);

-- Original mode: which debts a repayment settles, and how much of each.
-- Replaces repayments.debt_id: allows one repayment -> many debts and partial payment.
--   paid_amount    : part of the repayment, in the repayment's currency
--   applied_amount : how much of the debt it clears, in the debt's currency
--   (rate = applied_amount / paid_amount, derived, not stored)
CREATE TABLE repayment_allocations (
    repayment_id    BIGINT        NOT NULL REFERENCES repayments(repayment_id) ON DELETE CASCADE,
    debt_id         BIGINT        NOT NULL REFERENCES debt_items(debt_id),  -- RESTRICT: a paid debt can't vanish
    paid_amount     NUMERIC(14,2) NOT NULL CHECK (paid_amount > 0),
    applied_amount  NUMERIC(14,2) NOT NULL CHECK (applied_amount > 0),
    PRIMARY KEY (repayment_id, debt_id)
);

-- Simplified mode: user_a gives from_amount (from_currency) to user_b,
-- user_b gives to_amount (to_currency) to user_a. Rate = to/from, derived.
CREATE TABLE exchanges (
    exchange_id    BIGSERIAL     PRIMARY KEY,
    group_id       UUID          NOT NULL REFERENCES groups(group_id),
    user_a_id      BIGINT        NOT NULL REFERENCES users(user_id),
    user_b_id      BIGINT        NOT NULL REFERENCES users(user_id),
    from_currency  CHAR(3)       NOT NULL REFERENCES currencies(code) ON UPDATE CASCADE,
    from_amount    NUMERIC(14,2) NOT NULL CHECK (from_amount > 0),
    to_currency    CHAR(3)       NOT NULL REFERENCES currencies(code) ON UPDATE CASCADE,
    to_amount      NUMERIC(14,2) NOT NULL CHECK (to_amount > 0),
    rate_source    VARCHAR(10)   NOT NULL CHECK (rate_source IN ('market', 'manual')),
    exchange_date  DATE          NOT NULL,
    created_by     BIGINT        NOT NULL REFERENCES users(user_id),
    created_at     TIMESTAMPTZ   NOT NULL DEFAULT now(),
    updated_at     TIMESTAMPTZ   NOT NULL DEFAULT now(),
    version        INTEGER       NOT NULL DEFAULT 1,
    is_deleted     BOOLEAN       NOT NULL DEFAULT FALSE,
    CHECK (user_a_id <> user_b_id),
    CHECK (from_currency <> to_currency)
);

-- ─────────────────────────── change history (異動歷程) ──────────────────────
-- Written in the SAME transaction as the change it describes, so it lives in
-- the relational DB (not Mongo). Records who did what, not full old versions.

CREATE TABLE audit_logs (
    log_id       BIGSERIAL    PRIMARY KEY,
    group_id     UUID         REFERENCES groups(group_id),
    actor_id     BIGINT       NOT NULL REFERENCES users(user_id),
    entity_type  VARCHAR(20)  NOT NULL
                 CHECK (entity_type IN ('group', 'member', 'expense', 'repayment',
                                        'exchange', 'transfer', 'category',
                                        'currency', 'user')),
    entity_id    VARCHAR(40)  NOT NULL,
    action       VARCHAR(10)  NOT NULL
                 CHECK (action IN ('create', 'update', 'delete', 'restore', 'join', 'leave', 'switch')),
    summary      JSONB,                                 -- e.g. {"amount": [100, 120]}
    acted_at     TIMESTAMPTZ  NOT NULL DEFAULT now()
);

COMMIT;
