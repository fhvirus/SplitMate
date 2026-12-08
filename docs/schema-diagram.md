# Database schema (generated)

Generated from the live database by `backend/scripts/schema_diagram.py`. Do not edit by hand.
How it differs from the revised proposal: [`schema.md`](schema.md).

```mermaid
erDiagram
    users {
        bigint user_id PK
        varchar30 user_name
        varchar100 email UK
        varchar255 password_hash
        varchar10 role
        varchar10 status
        timestamptz created_at
    }
    groups {
        uuid group_id PK
        varchar50 group_name
        char3 base_currency FK
        varchar10 settlement_mode
        timestamptz mode_switched_at
        bigint created_by FK
        timestamptz created_at
    }
    group_members {
        uuid group_id PK,FK
        bigint user_id PK,FK
        timestamptz joined_at
        timestamptz left_at
    }
    expenses {
        bigint expense_id PK
        uuid group_id FK
        varchar50 title
        date expense_date
        char3 currency FK
        numeric_14_2 amount
        varchar10 split_method
        smallint category_id FK
        varchar255 notes
        uuid transfer_id FK,UK
        bigint created_by FK
        timestamptz created_at
        timestamptz updated_at
        integer version
        boolean is_deleted
    }
    expense_payers {
        bigint expense_id PK,FK
        bigint user_id PK,FK
        numeric_14_2 paid_amount
    }
    expense_splits {
        bigint expense_id PK,FK
        bigint user_id PK,FK
        numeric_14_2 owed_amount
        numeric_10_4 weight
    }
    debt_items {
        bigint debt_id PK
        bigint expense_id FK
        bigint creditor_id FK
        bigint debtor_id FK
        numeric_14_2 amount
    }
    repayments {
        bigint repayment_id PK
        uuid group_id FK
        bigint payer_id FK
        bigint payee_id FK
        char3 currency FK
        numeric_14_2 amount
        date repayment_date
        varchar255 notes
        uuid transfer_id FK,UK
        bigint created_by FK
        timestamptz created_at
        timestamptz updated_at
        integer version
        boolean is_deleted
    }
    repayment_allocations {
        bigint repayment_id PK,FK
        bigint debt_id PK,FK
        numeric_14_2 paid_amount
        numeric_14_2 applied_amount
    }
    exchanges {
        bigint exchange_id PK
        uuid group_id FK
        bigint user_a_id FK
        bigint user_b_id FK
        char3 from_currency FK
        numeric_14_2 from_amount
        char3 to_currency FK
        numeric_14_2 to_amount
        varchar10 rate_source
        date exchange_date
        bigint created_by FK
        timestamptz created_at
        timestamptz updated_at
        integer version
        boolean is_deleted
    }
    debt_transfers {
        uuid transfer_id PK
        uuid source_group_id FK
        uuid target_group_id FK
        bigint debtor_id FK
        bigint creditor_id FK
        bigint created_by FK
        timestamptz created_at
    }
    audit_logs {
        bigint log_id PK
        uuid group_id FK
        bigint actor_id FK
        varchar20 entity_type
        varchar40 entity_id
        varchar10 action
        jsonb summary
        timestamptz acted_at
    }
    currencies {
        char3 code PK
        varchar50 name
        smallint minor_unit
        boolean is_active
    }
    exchange_rates {
        char3 base_code PK,FK
        char3 quote_code PK,FK
        date rate_date PK
        numeric_18_8 rate
        varchar30 source
        timestamptz fetched_at
    }
    categories {
        smallint category_id PK
        varchar30 name UK
        boolean is_active
    }
    groups |o--o{ audit_logs : "group_id"
    users ||--o{ debt_items : "creditor_id"
    users ||--o{ debt_items : "debtor_id"
    expenses ||--o{ debt_items : "expense_id"
    users ||--o{ debt_transfers : "creditor_id"
    users ||--o{ debt_transfers : "debtor_id"
    groups ||--o{ debt_transfers : "source_group_id"
    groups ||--o{ debt_transfers : "target_group_id"
    currencies ||--o{ exchange_rates : "base_code"
    currencies ||--o{ exchange_rates : "quote_code"
    currencies ||--o{ exchanges : "from_currency"
    groups ||--o{ exchanges : "group_id"
    currencies ||--o{ exchanges : "to_currency"
    users ||--o{ exchanges : "user_a_id"
    users ||--o{ exchanges : "user_b_id"
    expenses ||--o{ expense_payers : "expense_id"
    users ||--o{ expense_payers : "user_id"
    expenses ||--o{ expense_splits : "expense_id"
    users ||--o{ expense_splits : "user_id"
    categories |o--o{ expenses : "category_id"
    currencies ||--o{ expenses : "currency"
    groups ||--o{ expenses : "group_id"
    debt_transfers |o--o| expenses : "transfer_id"
    groups ||--o{ group_members : "group_id"
    users ||--o{ group_members : "user_id"
    currencies ||--o{ groups : "base_currency"
    debt_items ||--o{ repayment_allocations : "debt_id"
    repayments ||--o{ repayment_allocations : "repayment_id"
    currencies ||--o{ repayments : "currency"
    groups ||--o{ repayments : "group_id"
    users ||--o{ repayments : "payee_id"
    users ||--o{ repayments : "payer_id"
    debt_transfers |o--o| repayments : "transfer_id"
```
